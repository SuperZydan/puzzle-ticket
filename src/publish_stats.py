"""Write stats.json from the local run log and git-push it (stats.json only).

stats.json holds totals and the last 30 runs. It never holds a key or a chunk
range. Writing and pushing are refused while a possible hit is pending (HIT.lock or
a key file in the private folder).
Big numbers are strings: totals pass 2^53, which JavaScript can't hold exactly.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import datetime, timezone

from common import ROOT, hit_pending, human_keys, load_config, looks_secret, paths, read_jsonl, sci


def build_stats(cfg: dict, runs: list[dict]) -> dict:
    lo, hi = int(cfg["range_start_hex"], 16), int(cfg["range_end_hex"], 16)
    range_size = hi - lo + 1
    tickets = [r for r in runs if int(r.get("keys", "0")) > 0]
    total = sum(int(r["keys"]) for r in tickets)
    last = tickets[-1] if tickets else None
    recent = [{
        "day": r["day"],
        "ended_utc": r["ended_utc"],
        "keys": r["keys"],
        "seconds": r["seconds"],
        "keys_per_second": r["keys_per_second"],
        "result": "no luck",
    } for r in tickets[-30:]][::-1]
    stats = {
        "project": "Daily Puzzle Ticket",
        "puzzle": cfg["puzzle"],
        "address": cfg["address"],
        "prize_btc": cfg["website"]["prize_btc"],
        "range": {"start_hex": cfg["range_start_hex"], "end_hex": cfg["range_end_hex"],
                  "size": str(range_size), "size_sci": sci(range_size)},
        "minutes_per_day": cfg["minutes_per_day"],
        "status": "searching",
        "day": len(tickets),
        "keys_last_run": last["keys"] if last else "0",
        "keys_last_run_human": human_keys(int(last["keys"])) if last else "0",
        "keys_per_second_last_run": last["keys_per_second"] if last else 0,
        "total_keys": str(total),
        "total_keys_human": human_keys(total),
        "coverage_percent": sci(total / range_size * 100, 3),
        "odds_last_run": f"1 in {sci(range_size / int(last['keys']))}" if last else None,
        "last_run_utc": last["ended_utc"] if last else None,
        "updated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "recent_runs": recent,
    }
    return stats


def write_stats(cfg: dict) -> dict:
    p = paths(cfg)
    if hit_pending(p):
        raise SystemExit("Possible hit pending: not writing stats.json.")
    stats = build_stats(cfg, read_jsonl(p.runs))
    text = json.dumps(stats, indent=2) + "\n"
    known = (cfg["range_start_hex"], cfg["range_end_hex"], stats["range"]["size"])
    scrubbed = text
    for k in known:
        scrubbed = scrubbed.replace(k, "")
    if looks_secret(scrubbed):
        raise SystemExit("stats.json would contain a long hex string: refusing.")
    p.stats.write_text(text, encoding="utf-8")
    return stats


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=check,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def git_push_stats(cfg: dict, day: int) -> str:
    if hit_pending(paths(cfg)):
        return "Possible hit pending: not pushing."
    if git("remote", "get-url", "origin", check=False).returncode != 0:
        return "no git remote yet: stats.json written locally only."
    branch = cfg.get("git_branch", "main")
    git("add", "--", "stats.json")
    # Commit only stats.json, whatever else happens to be staged.
    c = git("commit", "-m", f"Day {day} stats", "--", "stats.json", check=False)
    if c.returncode != 0 and "nothing to commit" not in (c.stdout + c.stderr):
        return f"git commit failed: {(c.stderr or c.stdout).strip()[:200]}"
    # Privacy gate: the nightly push may only carry stats.json. Any other unpushed
    # change (a code edit committed locally) has to be reviewed and pushed by hand.
    git("fetch", "origin", branch, check=False)
    changed = git("diff", "--name-only", f"origin/{branch}..HEAD", check=False)
    if changed.returncode != 0:
        return f"couldn't compare with origin/{branch}: not pushing."
    others = sorted({f for f in changed.stdout.split() if f != "stats.json"})
    if others:
        return f"not pushing: unpushed commits also change {', '.join(others)} (review and push by hand)."
    for attempt in range(4):
        r = git("push", "origin", f"HEAD:{branch}", check=False)
        if r.returncode == 0:
            return "pushed stats.json"
        time.sleep(2 ** (attempt + 1))
    return f"git push failed: {r.stderr.strip()[:200]}"


def publish(cfg: dict, push: bool = True) -> str:
    if cfg.get("test_mode") or not cfg["website"].get("publish"):
        return "publishing off for this config."
    stats = write_stats(cfg)
    return git_push_stats(cfg, stats["day"]) if push else "stats.json written (no push)."


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--no-push", action="store_true")
    args = ap.parse_args()
    print(publish(load_config(args.config), push=not args.no_push))


if __name__ == "__main__":
    main()
