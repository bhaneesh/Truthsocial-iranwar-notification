#!/usr/bin/env python3
"""
Trump Truth Social monitor.
Polls Trump's Truth Social feed, uses Groq (Llama 3.3 70B) to classify posts
about Iran war or Oil, and sends ntfy.sh phone notifications on matches.
"""

import os
import sys
import json
import re
import logging
from datetime import datetime, timezone, timedelta
from pathlib import Path

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%SZ",
)
log = logging.getLogger(__name__)

TRUTH_SOCIAL_BASE = "https://truthsocial.com"
TRUMP_HANDLE = "realDonaldTrump"
STATE_FILE = Path("state/last_seen_id.txt")

# Broad keyword pre-filter — casts a wide net before calling LLM
BROAD_KEYWORDS = [
    "iran", "iranian", "tehran", "nuclear", "hormuz", "irgc",
    "khamenei", "persian", "sanctions", "sanction",
    "oil", "crude", "opec", "barrel", "petroleum", "gas price", "energy",
    "war", "military", "strike", "bomb", "attack", "missile",
]

GROQ_SYSTEM_PROMPT = """You analyze Truth Social posts by Donald Trump.
Classify whether this post is about any of these topics:
- IRAN_WAR: military conflict, threats, sanctions, nuclear deal, or tensions involving Iran
- OIL: oil prices, OPEC, crude oil, energy markets, oil production, or petroleum
- BOTH: covers both topics above
- NEITHER: not meaningfully about either topic

Reply with ONLY one word: IRAN_WAR, OIL, BOTH, or NEITHER."""

DRY_RUN = os.getenv("DRY_RUN", "").lower() in ("1", "true", "yes")


def get_trump_account_id() -> str:
    url = f"{TRUTH_SOCIAL_BASE}/api/v1/accounts/lookup"
    resp = requests.get(url, params={"acct": TRUMP_HANDLE}, timeout=15,
                        headers={"User-Agent": "TruthMonitor/1.0"})
    resp.raise_for_status()
    data = resp.json()
    account_id = data["id"]
    log.info("Resolved @%s → account id %s", TRUMP_HANDLE, account_id)
    return account_id


def fetch_statuses(account_id: str, since_id: str) -> list[dict]:
    url = f"{TRUTH_SOCIAL_BASE}/api/v1/accounts/{account_id}/statuses"
    params = {"limit": 40, "exclude_replies": "false", "exclude_reblogs": "false"}
    if since_id != "0":
        params["since_id"] = since_id
    resp = requests.get(url, params=params, timeout=15,
                        headers={"User-Agent": "TruthMonitor/1.0"})
    resp.raise_for_status()
    return resp.json()


def strip_html(text: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    text = re.sub(r"&quot;", '"', text)
    return text.strip()


def might_be_relevant(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in BROAD_KEYWORDS)


def classify_with_groq(text: str, api_key: str) -> str:
    try:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "llama-3.3-70b-versatile",
                "messages": [
                    {"role": "system", "content": GROQ_SYSTEM_PROMPT},
                    {"role": "user", "content": text[:2000]},
                ],
                "max_tokens": 10,
                "temperature": 0,
            },
            timeout=20,
        )
        resp.raise_for_status()
        result = resp.json()["choices"][0]["message"]["content"].strip().upper()
        for label in ("IRAN_WAR", "OIL", "BOTH", "NEITHER"):
            if label in result:
                return label
        log.warning("Unexpected Groq response: %r", result)
        return "NEITHER"
    except Exception as exc:
        log.error("Groq classification failed: %s", exc)
        return "NEITHER"


def send_notification(topic: str, post_text: str, post_id: str, label: str) -> None:
    label_display = {"IRAN_WAR": "Iran/War", "OIL": "Oil/Energy", "BOTH": "Iran/War & Oil"}.get(
        label, label
    )
    title = f"Trump posted about {label_display}"
    body = post_text[:300]
    post_url = f"https://truthsocial.com/@{TRUMP_HANDLE}/{post_id}"
    message = f"{body}\n\n{post_url}"

    if DRY_RUN:
        log.info("[DRY RUN] Would notify: %s — %s", title, message[:80])
        return

    try:
        resp = requests.post(
            f"https://ntfy.sh/{topic}",
            data=message.encode("utf-8"),
            headers={
                "Title": title,
                "Priority": "high",
                "Tags": "rotating_light,newspaper",
                "Content-Type": "text/plain; charset=utf-8",
            },
            timeout=10,
        )
        resp.raise_for_status()
        log.info("Notification sent: %s (post %s)", label, post_id)
    except Exception as exc:
        log.error("ntfy.sh send failed: %s", exc)


def load_last_seen_id() -> str:
    if STATE_FILE.exists():
        return STATE_FILE.read_text().strip() or "0"
    return "0"


def save_last_seen_id(post_id: str) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(post_id + "\n")


def is_recent_enough(status: dict, hours: int = 24) -> bool:
    """On first run (last_seen_id=0) avoid spamming old posts."""
    created = status.get("created_at", "")
    if not created:
        return True
    try:
        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
        return dt >= datetime.now(tz=timezone.utc) - timedelta(hours=hours)
    except Exception:
        return True


def main() -> None:
    ntfy_topic = os.getenv("NTFY_TOPIC", "").strip()
    groq_api_key = os.getenv("GROQ_API_KEY", "").strip()

    if not ntfy_topic:
        log.error("NTFY_TOPIC env var is not set. Exiting.")
        sys.exit(1)
    if not groq_api_key:
        log.error("GROQ_API_KEY env var is not set. Exiting.")
        sys.exit(1)

    last_seen_id = load_last_seen_id()
    first_run = last_seen_id == "0"
    log.info("Starting monitor. last_seen_id=%s first_run=%s dry_run=%s",
             last_seen_id, first_run, DRY_RUN)

    try:
        account_id = get_trump_account_id()
        statuses = fetch_statuses(account_id, last_seen_id)
    except Exception as exc:
        log.error("Failed to fetch Truth Social data: %s", exc)
        sys.exit(0)  # Don't fail the workflow — retry next cycle

    log.info("Fetched %d new statuses", len(statuses))

    if not statuses:
        log.info("No new posts since last run.")
        return

    # Statuses come newest-first; track the highest ID to save as state
    newest_id = statuses[0]["id"]

    matched = 0
    for status in reversed(statuses):  # process oldest-first
        if first_run and not is_recent_enough(status):
            continue

        content_html = status.get("content", "") or ""
        # Truth Social reposts have a reblog field with the original content
        reblog = status.get("reblog")
        if reblog and not content_html:
            content_html = reblog.get("content", "") or ""

        post_text = strip_html(content_html)
        post_id = status["id"]

        if not post_text:
            continue

        if not might_be_relevant(post_text):
            log.debug("Post %s skipped by pre-filter.", post_id)
            continue

        log.info("Post %s passed pre-filter; sending to Groq...", post_id)
        label = classify_with_groq(post_text, groq_api_key)
        log.info("Post %s classified as: %s", post_id, label)

        if label in ("IRAN_WAR", "OIL", "BOTH"):
            send_notification(ntfy_topic, post_text, post_id, label)
            matched += 1

    save_last_seen_id(newest_id)
    log.info("Done. Processed %d statuses, %d matched. New state: %s",
             len(statuses), matched, newest_id)


if __name__ == "__main__":
    main()
