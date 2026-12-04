"""Post a message to Discord through the webhook in the PUZZLE_DISCORD_WEBHOOK env var.

The webhook URL is never stored in a file or printed. Messages that contain a long hex
run (anything that could be a private key) are refused, nothing is posted while a
possible hit is pending, and allowed_mentions is empty, so a post can never ping
@everyone, @here, a role or a user.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

from common import hit_pending, looks_secret, paths

UA = "PuzzleTicket/1.0 (+https://superzydanofficial.com/lab/puzzle-ticket)"


def webhook_url(env_name: str) -> str | None:
    url = os.environ.get(env_name)
    if not url and sys.platform == "win32":
        # A user env var set after this session started isn't in os.environ yet.
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
                url = winreg.QueryValueEx(k, env_name)[0]
        except OSError:
            url = None
    return url or None


def post(content: str, cfg: dict, dry_run: bool = False) -> bool:
    if looks_secret(content):
        raise RuntimeError("Refusing to post: message contains a long hex string.")
    if hit_pending(paths(cfg)):
        print("Discord: possible hit pending, posting nothing.")
        return False
    d = cfg.get("discord", {})
    if dry_run:
        print(f"[discord dry-run] {content}")
        return True
    if not d.get("enabled"):
        return False
    url = webhook_url(d.get("webhook_env", "PUZZLE_DISCORD_WEBHOOK"))
    if not url:
        print("Discord: webhook env var not set, skipping post.")
        return False
    body = json.dumps({
        "content": content,
        "username": d.get("username", "Puzzle Ticket"),
        "allowed_mentions": {"parse": []},
    }).encode()
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20):
                return True
        except urllib.error.HTTPError as e:
            print(f"Discord: HTTP {e.code} (attempt {attempt + 1})")
        except urllib.error.URLError as e:
            print(f"Discord: {e.reason} (attempt {attempt + 1})")
    return False


if __name__ == "__main__":
    from common import load_config
    msg = " ".join(sys.argv[1:]) or "Puzzle Ticket test post."
    ok = post(msg, load_config())
    print("posted" if ok else "not posted")
