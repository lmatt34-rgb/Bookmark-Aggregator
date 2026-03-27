#!/usr/bin/env python3
"""
Bookmark Aggregator
===================
Syncs Reddit saved posts/comments and TikTok bookmarks to a Notion database.
Generates AI summaries via the Claude API and tracks seen items to avoid duplicates.

Usage:
    python bookmark_aggregator.py

Configuration:
    Edit config.json with your API credentials before running.
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# ── dependency check ────────────────────────────────────────────────────────
try:
    import praw
    from anthropic import Anthropic
    from notion_client import Client as NotionClient
    from playwright.sync_api import sync_playwright
except ImportError as e:
    print(f"\n[ERROR] Missing dependency: {e}")
    print("Please run:  pip install praw anthropic notion-client playwright")
    print("Then:        playwright install chromium")
    sys.exit(1)

# ── paths ────────────────────────────────────────────────────────────────────
SCRIPT_DIR    = Path(__file__).parent
CONFIG_FILE   = SCRIPT_DIR / "config.json"
STATE_FILE    = SCRIPT_DIR / "state.json"
COOKIES_FILE  = SCRIPT_DIR / "tiktok_cookies.json"

# ── Notion database ──────────────────────────────────────────────────────────
NOTION_DB_ID = "64280df0eac147318eb94eae6bd61565"


# ════════════════════════════════════════════════════════════════════════════
# Helpers
# ════════════════════════════════════════════════════════════════════════════

def load_config() -> dict:
    """Load credentials from config.json."""
    if not CONFIG_FILE.exists():
        print(f"[ERROR] config.json not found at {CONFIG_FILE}")
        print("Copy config.template.json → config.json and fill in your credentials.")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        return json.load(f)


def load_state() -> dict:
    """Load persisted state (seen IDs, last-run timestamp)."""
    if STATE_FILE.exists():
        with open(STATE_FILE) as f:
            return json.load(f)
    return {"seen_reddit_ids": [], "seen_tiktok_ids": [], "last_run": None}


def save_state(state: dict) -> None:
    """Persist state to disk."""
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)


def summarize(client: Anthropic, text: str, content_type: str, platform: str) -> str:
    """
    Use Claude Haiku to produce a 1-2 sentence summary.
    Falls back to a truncated excerpt if the API call fails.
    """
    if not text or len(text.strip()) < 10:
        return "No text content available to summarize."

    prompt = (
        f"Summarize this {platform} {content_type} in 1-2 concise sentences, "
        f"capturing the key point or takeaway:\n\n{text[:3000]}"
    )
    try:
        resp = client.messages.create(
            model="claude-haiku-4-5-20251001",
            max_tokens=150,
            messages=[{"role": "user", "content": prompt}],
        )
        return resp.content[0].text.strip()
    except Exception as e:
        print(f"  [warn] Summary API call failed: {e}")
        return text[:300] + ("…" if len(text) > 300 else "")


def add_to_notion(notion: NotionClient, item: dict) -> None:
    """Create a new page in the Notion Bookmark Aggregator database."""
    properties = {
        "Name": {
            "title": [{"text": {"content": item["name"][:2000]}}]
        },
        "URL": {"url": item["url"]},
        "Platform": {"select": {"name": item["platform"]}},
        "Content Type": {"select": {"name": item["content_type"]}},
        "Summary": {
            "rich_text": [{"text": {"content": item["summary"][:2000]}}]
        },
        "Source": {
            "rich_text": [{"text": {"content": item["source"][:200]}}]
        },
    }
    if item.get("date_bookmarked"):
        properties["Date Bookmarked"] = {
            "date": {"start": item["date_bookmarked"]}
        }

    notion.pages.create(
        parent={"database_id": NOTION_DB_ID},
        properties=properties,
    )


# ════════════════════════════════════════════════════════════════════════════
# Reddit
# ════════════════════════════════════════════════════════════════════════════

def fetch_reddit_saved(config: dict, state: dict, ai: Anthropic) -> list:
    """
    Pull saved Reddit posts and comments for the configured user.
    Returns a list of Notion-ready dicts for items not yet seen.
    """
    cfg = config.get("reddit", {})
    required = ["client_id", "client_secret", "username", "password"]
    if not all(cfg.get(k) for k in required):
        print("[Reddit] Credentials incomplete — skipping Reddit.")
        return []

    print("\n[Reddit] Fetching saved items…")
    reddit = praw.Reddit(
        client_id=cfg["client_id"],
        client_secret=cfg["client_secret"],
        username=cfg["username"],
        password=cfg["password"],
        user_agent=f"BookmarkAggregator/1.0 by u/{cfg['username']}",
    )

    seen_ids   = set(state.get("seen_reddit_ids", []))
    new_items  = []
    fetch_limit = config.get("settings", {}).get("reddit_fetch_limit", 100)

    try:
        for saved in reddit.user.me().saved(limit=fetch_limit):
            iid = saved.id
            if iid in seen_ids:
                continue

            if isinstance(saved, praw.models.Submission):
                title        = saved.title
                url          = f"https://www.reddit.com{saved.permalink}"
                source       = f"r/{saved.subreddit.display_name}"
                content_type = "Post"
                raw_text     = (
                    saved.selftext
                    if saved.is_self
                    else f"[Link post → {saved.url}]"
                )
                summary_input = f"Title: {title}\n\n{raw_text}"

            else:  # Comment
                title        = f"Comment on: {saved.link_title}"
                url          = f"https://www.reddit.com{saved.permalink}"
                source       = f"r/{saved.subreddit.display_name}"
                content_type = "Comment"
                summary_input = f"Post: {saved.link_title}\n\nComment: {saved.body}"

            print(f"  • [{content_type}] {title[:70]}…")
            summary = summarize(ai, summary_input, content_type.lower(), "Reddit")
            saved_at = datetime.fromtimestamp(
                saved.created_utc, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%S+00:00")

            new_items.append({
                "name":            title,
                "url":             url,
                "platform":        "Reddit",
                "content_type":    content_type,
                "summary":         summary,
                "source":          source,
                "date_bookmarked": saved_at,
                "_id":             iid,
            })
            seen_ids.add(iid)

    except Exception as e:
        print(f"  [error] Reddit fetch failed: {e}")

    state["seen_reddit_ids"] = list(seen_ids)
    print(f"  → {len(new_items)} new Reddit items.")
    return new_items


# ════════════════════════════════════════════════════════════════════════════
# TikTok
# ════════════════════════════════════════════════════════════════════════════

def _tiktok_login(page, cfg: dict) -> None:
    """Attempt email/password login on TikTok."""
    print("  Logging in to TikTok…")
    page.goto(
        "https://www.tiktok.com/login/phone-or-email/email",
        wait_until="networkidle",
        timeout=30_000,
    )
    time.sleep(3)

    # TikTok's login form selectors can shift; try a couple of patterns.
    for sel in ['input[name="username"]', 'input[placeholder*="email" i]', 'input[type="text"]']:
        el = page.query_selector(sel)
        if el:
            el.fill(cfg["username"])
            break

    time.sleep(0.8)

    for sel in ['input[type="password"]', 'input[name="password"]']:
        el = page.query_selector(sel)
        if el:
            el.fill(cfg["password"])
            break

    time.sleep(0.8)
    page.keyboard.press("Enter")
    time.sleep(6)


def _collect_video_links(page) -> list[dict]:
    """Scrape visible video anchors from the current page."""
    videos = []
    anchors = page.query_selector_all("a[href*='/video/']")
    for a in anchors:
        href = a.get_attribute("href") or ""
        m = re.search(r"/video/(\d+)", href)
        if m:
            videos.append({
                "id":  m.group(1),
                "url": href if href.startswith("http") else f"https://www.tiktok.com{href}",
            })
    return videos


def fetch_tiktok_bookmarks(config: dict, state: dict, ai: Anthropic) -> list:
    """
    Use Playwright to log into TikTok and scrape the Favorites tab.
    Cookies are cached to SCRIPT_DIR/tiktok_cookies.json so re-login
    is only needed when the session expires.
    """
    cfg = config.get("tiktok", {})
    if not all(cfg.get(k) for k in ["username", "password"]):
        print("[TikTok] Credentials incomplete — skipping TikTok.")
        return []

    print("\n[TikTok] Fetching bookmarks via browser automation…")
    seen_ids  = set(state.get("seen_tiktok_ids", []))
    new_items = []
    scroll_passes = config.get("settings", {}).get("tiktok_scroll_passes", 5)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, args=["--no-sandbox"])
        ctx = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            viewport={"width": 1280, "height": 800},
        )

        try:
            # Restore saved session if available
            if COOKIES_FILE.exists():
                with open(COOKIES_FILE) as f:
                    ctx.add_cookies(json.load(f))

            page = ctx.new_page()
            page.goto("https://www.tiktok.com/", wait_until="networkidle", timeout=30_000)
            time.sleep(2)

            # Log in if needed
            logged_in = page.query_selector('[data-e2e="profile-icon"], [href*="/profile"]')
            if not logged_in:
                _tiktok_login(page, cfg)
                # Persist new cookies
                with open(COOKIES_FILE, "w") as f:
                    json.dump(ctx.cookies(), f, indent=2)

            # Navigate to profile → Favorites tab
            tt_username = cfg.get("tiktok_username") or cfg["username"]
            page.goto(
                f"https://www.tiktok.com/@{tt_username}",
                wait_until="networkidle",
                timeout=30_000,
            )
            time.sleep(3)

            # Try clicking the Favorites tab
            for fav_sel in [
                '[data-e2e="favorites-tab"]',
                'div[class*="FavoritesTab"]',
                'a[href*="?tab=favorites"]',
            ]:
                tab = page.query_selector(fav_sel)
                if tab:
                    tab.click()
                    time.sleep(3)
                    break

            # Scroll to load more videos
            all_links: dict[str, str] = {}
            for _ in range(scroll_passes):
                for v in _collect_video_links(page):
                    all_links[v["id"]] = v["url"]
                page.keyboard.press("End")
                time.sleep(2)

            print(f"  Found {len(all_links)} total bookmarked videos.")

            # Visit each new video for its caption/creator
            for vid_id, vid_url in all_links.items():
                if vid_id in seen_ids:
                    continue
                try:
                    page.goto(vid_url, wait_until="networkidle", timeout=20_000)
                    time.sleep(2)

                    caption_el = page.query_selector(
                        '[data-e2e="browse-video-desc"], '
                        '[data-e2e="video-desc"], '
                        'span[class*="SpanText"]'
                    )
                    caption = caption_el.inner_text().strip() if caption_el else ""

                    author_el = page.query_selector(
                        '[data-e2e="browse-username"], '
                        '[data-e2e="video-author-uniqueid"]'
                    )
                    author = author_el.inner_text().strip() if author_el else "unknown"

                    title   = caption[:120] if caption else f"TikTok video by @{author}"
                    summary = summarize(ai, caption or title, "video caption", "TikTok")

                    print(f"  • [Video] {title[:70]}…")
                    new_items.append({
                        "name":            title,
                        "url":             vid_url,
                        "platform":        "TikTok",
                        "content_type":    "Video",
                        "summary":         summary,
                        "source":          f"@{author}",
                        "date_bookmarked": datetime.now(timezone.utc).strftime(
                            "%Y-%m-%dT%H:%M:%S+00:00"
                        ),
                        "_id": vid_id,
                    })
                    seen_ids.add(vid_id)
                    time.sleep(1)

                except Exception as e:
                    print(f"  [warn] Could not process video {vid_id}: {e}")

        except Exception as e:
            print(f"  [error] TikTok automation failed: {e}")
        finally:
            browser.close()

    state["seen_tiktok_ids"] = list(seen_ids)
    print(f"  → {len(new_items)} new TikTok items.")
    return new_items


# ════════════════════════════════════════════════════════════════════════════
# Main
# ════════════════════════════════════════════════════════════════════════════

def main() -> None:
    print("=" * 55)
    print("  Bookmark Aggregator")
    print(f"  {datetime.now().strftime('%A, %B %d %Y  %H:%M:%S')}")
    print("=" * 55)

    config = load_config()
    state  = load_state()

    ai     = Anthropic(api_key=config["anthropic_api_key"])
    notion = NotionClient(auth=config["notion_token"])

    new_items: list[dict] = []
    new_items.extend(fetch_reddit_saved(config, state, ai))
    new_items.extend(fetch_tiktok_bookmarks(config, state, ai))

    if new_items:
        print(f"\n[Notion] Pushing {len(new_items)} items…")
        success = 0
        for item in new_items:
            try:
                add_to_notion(notion, item)
                print(f"  ✓ {item['platform']:7s} | {item['name'][:60]}")
                success += 1
            except Exception as e:
                print(f"  ✗ Failed: {item['name'][:50]} — {e}")
        print(f"\n  Done. {success}/{len(new_items)} items added to Notion.")
    else:
        print("\nNo new bookmarks found since last run.")

    state["last_run"] = datetime.now(timezone.utc).isoformat()
    save_state(state)


if __name__ == "__main__":
    main()
