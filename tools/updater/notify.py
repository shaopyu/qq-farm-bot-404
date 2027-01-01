#!/usr/bin/env python3
"""Send a ServerChan or Bark notification using the token configured in the bot's own
offline-reminder settings. Secrets are read from store.json and never printed.

Usage: notify.py <title> <body>
Exit codes: 0 ok, 2 no usable config, 3 rejected, 4 request failed.
"""
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

DATA_DIR = os.environ.get("DATA_DIR", "/var/lib/docker/volumes/qq-farm-data/_data")
STORE = os.environ.get("STORE_FILE", os.path.join(DATA_DIR, "store.json"))
NOTIFY_GROUP = os.environ.get("NOTIFY_GROUP", "qq-farm-bot")
BARK_PUSH = "https://api.day.app/push"


def build_request(channel, token, title, body):
    if channel == "serverchan":
        v3 = re.fullmatch(r"sctp([0-9]+)t[A-Za-z0-9_-]+", token)
        if v3:
            base = f"https://{v3[1]}.push.ft07.com/send"
        elif re.fullmatch(r"SCT[A-Za-z0-9_-]+", token):
            base = "https://sctapi.ftqq.com"
        else:
            return None
        return urllib.request.Request(
            f"{base}/{token}.send",
            data=urllib.parse.urlencode({"title": title, "desp": body}).encode("ascii"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    if channel == "bark" and token:
        payload = {"device_key": token, "title": title, "body": body, "group": NOTIFY_GROUP}
        return urllib.request.Request(
            BARK_PUSH, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"}
        )
    return None


def main() -> int:
    if len(sys.argv) < 3:
        return 2
    title, body = sys.argv[1], sys.argv[2]

    try:
        with open(STORE, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        return 2

    reminder = cfg.get("offlineReminder") or {}
    channel = str(reminder.get("channel") or "").strip().lower()
    token = str(reminder.get("token") or "").strip()
    if "--auth-guard" in sys.argv[3:] and (reminder.get("notificationTypes") or {}).get("offline") is False:
        return 2
    req = build_request(channel, token, title, body)
    if req is None:
        return 2
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
    except (OSError, ValueError):
        return 4
    expected = "0" if channel == "serverchan" else "200"
    return 0 if isinstance(data, dict) and str(data.get("code")) == expected else 3


if __name__ == "__main__":
    sys.exit(main())
