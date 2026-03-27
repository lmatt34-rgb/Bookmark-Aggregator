# Bookmark Aggregator — Setup Guide

This tool syncs your Reddit saved posts/comments and TikTok bookmarks into a Notion database, with AI-generated summaries. It runs automatically every morning at 8 AM.

---

## Step 1 — Copy the config file

In the `link aggregator` folder, duplicate `config.template.json` and rename the copy to `config.json`. This file holds all your credentials. **Never share or commit `config.json`.**

---

## Step 2 — Reddit API credentials

Reddit requires a free "script" app to access your saved posts.

1. Log in to Reddit and go to: **https://www.reddit.com/prefs/apps**
2. Scroll to the bottom and click **"create another app…"**
3. Fill in the form:
   - **Name:** BookmarkAggregator (or any name)
   - **Type:** Select **script**
   - **Description:** (leave blank)
   - **Redirect URI:** `http://localhost:8080`
4. Click **Create app**
5. You'll see your new app. Note down:
   - **Client ID** — the short string directly under the app name (looks like `AbCdEf1234567`)
   - **Client Secret** — labeled "secret" (looks like `xYz-longstring`)

In `config.json`, fill in:

```json
"reddit": {
    "client_id":     "AbCdEf1234567",
    "client_secret": "xYz-longstring",
    "username":      "your_reddit_username",
    "password":      "your_reddit_password"
}
```

---

## Step 3 — TikTok credentials

The tool uses browser automation to log into TikTok's website and scrape your Favorites tab. Provide the email/phone and password you use to log in at tiktok.com.

In `config.json`, fill in:

```json
"tiktok": {
    "username":        "your@email.com",
    "password":        "your_tiktok_password",
    "tiktok_username": "yourhandle"
}
```

- `username` / `password` — your TikTok login credentials
- `tiktok_username` — your TikTok handle **without** the `@` (e.g. `mattsmith`, not `@mattsmith`)

> **Note:** After the first successful login, a `tiktok_cookies.json` file is saved so re-login is not needed on every run. If you see TikTok login errors after a while, delete `tiktok_cookies.json` and the tool will log in fresh.

---

## Step 4 — Anthropic API key

The tool uses Claude Haiku to generate summaries. Get a key at **https://console.anthropic.com** → API keys.

In `config.json`:

```json
"anthropic_api_key": "sk-ant-..."
```

---

## Step 5 — Notion integration token

The tool writes directly to your Notion workspace using an integration token.

1. Go to **https://www.notion.so/profile/integrations**
2. Click **"New integration"**
3. Give it a name (e.g. "Bookmark Aggregator"), select your workspace, and click **Save**
4. Copy the **Internal Integration Token** (starts with `ntn_` or `secret_`)
5. Go to your **Bookmark Aggregator** database in Notion, click the `•••` menu (top right), then **"Connections"**, and add your integration

In `config.json`:

```json
"notion_token": "ntn_..."
```

---

## Step 6 — Install dependencies

Open a terminal in the `link aggregator` folder and run:

```bash
pip install praw anthropic notion-client playwright
playwright install chromium
```

---

## Step 7 — Test it

Run the script once manually to confirm everything works:

```bash
python3 bookmark_aggregator.py
```

You should see it fetch your Reddit saved items and TikTok bookmarks, generate summaries, and push them to Notion. Check your **Bookmark Aggregator** database in Notion to verify entries appear.

---

## Automatic daily runs

The tool is already scheduled to run every day at 8 AM. You can also trigger it manually from the **Scheduled** section in the Claude sidebar.

### First manual run (recommended)
Click **"Run now"** in the sidebar on the `bookmark-aggregator-daily` task. This pre-approves all the tool permissions so future automatic runs don't pause to ask.

---

## File reference

| File | Purpose |
|---|---|
| `bookmark_aggregator.py` | Main script |
| `config.json` | Your credentials (create from template) |
| `config.template.json` | Blank credential template |
| `state.json` | Tracks already-synced items (auto-created) |
| `tiktok_cookies.json` | Saved TikTok session (auto-created) |
| `requirements.txt` | Python dependencies |

---

## Troubleshooting

**Reddit error: "invalid_grant"** — Double-check your Reddit username and password in `config.json`. Make sure there are no extra spaces.

**Reddit error: "received 403"** — Your Reddit app type must be "script", not "web app" or "installed app".

**TikTok: CAPTCHA or login wall** — TikTok sometimes requires CAPTCHA during login. Delete `tiktok_cookies.json`, then log in to tiktok.com in your regular browser to clear any challenges, then re-run the script.

**Notion error: "Could not find database"** — Make sure you've added your Notion integration as a connection on the Bookmark Aggregator database (Step 5).

**No summaries / Anthropic error** — Check your Anthropic API key and that your account has credits.
