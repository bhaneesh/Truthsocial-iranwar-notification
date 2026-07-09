# Truthsocial-iranwar-notification

Monitors Donald Trump's Truth Social posts every 5 minutes via GitHub Actions.
Uses **Groq (Llama 3.3 70B)** to classify posts about **Iran/War** or **Oil**,
and sends a **push notification to your phone via ntfy.sh** when a match is detected.

## How it works

```
GitHub Actions (every 5 min)
  → fetch Trump's latest Truth Social posts
  → keyword pre-filter (fast, free)
  → Groq LLM classification (free tier, accurate context understanding)
  → ntfy.sh push notification to your phone (if IRAN_WAR / OIL / BOTH)
  → commit updated state back to repo (prevents duplicate alerts)
```

## Setup

### 1. Install the ntfy app on your phone
- iOS: [App Store](https://apps.apple.com/us/app/ntfy/id1625396347)
- Android: [Google Play](https://play.google.com/store/apps/details?id=io.heckel.ntfy) or [F-Droid](https://f-droid.org/en/packages/io.heckel.ntfy/)

Open the app → tap **+** → subscribe to a unique topic name you invent, e.g.:
```
trump-iran-oil-yourname123
```
Make the topic name long and random so others can't subscribe to it.

### 2. Get a free Groq API key
1. Go to [console.groq.com](https://console.groq.com) and sign up (free, no credit card)
2. Click **API Keys** → **Create API Key**
3. Copy the key

### 3. Add GitHub Actions secrets
In this repository: **Settings → Secrets and variables → Actions → New repository secret**

| Secret name   | Value                                |
|---------------|--------------------------------------|
| `NTFY_TOPIC`  | Your ntfy topic name (e.g. `trump-iran-oil-yourname123`) |
| `GROQ_API_KEY`| Your Groq API key                    |

### 4. Enable GitHub Actions
Go to the **Actions** tab in this repository and click **"I understand my workflows, go ahead and enable them"** if prompted.

### 5. Test it
Go to **Actions → Trump Truth Social Monitor → Run workflow** to trigger a manual run.
Check the logs to confirm it ran successfully.

## Dry run (testing without notifications)
Add `DRY_RUN=1` as a workflow environment variable to test the logic without
actually sending notifications. The script will log what it *would* have sent.

## Notification format

```
Title:   Trump posted about Iran/War
Body:    <first 300 chars of post>

         https://truthsocial.com/@realDonaldTrump/<post_id>
Priority: High
```

## Files

| File | Purpose |
|------|---------|
| `monitor.py` | Main poller — Truth Social → Groq → ntfy.sh |
| `requirements.txt` | Python dependencies (`requests`, `groq`) |
| `.github/workflows/monitor.yml` | GitHub Actions cron workflow |
| `state/last_seen_id.txt` | Tracks the last processed post ID (auto-updated) |
