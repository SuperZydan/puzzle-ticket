"""Daily Puzzle Ticket: one time-boxed solver run against Bitcoin Puzzle #160.

Flow: refuse if a HIT.lock exists -> pick + reserve an unused chunk -> run the
solver for the daily budget -> log -> publish stats.json -> post to Discord.

On a possible hit (see handle_possible_hit): the key exists only in
FOUND_KEY_DO_NOT_SHARE.txt in the private folder outside the repo, written by the
solver. This script never reads it or prints it. It writes HIT.lock so no later run
starts, and stops: no stats.json, no git, no Discord. The public side looks like a
night the PC was off. The only alert is a local one, on this PC.
Nothing in this project builds or broadcasts a transaction.
"""
from __future__ import annotations

import argparse
import ctypes
import logging
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

from chunk_picker import pick_chunk, reserve
from common import (ADDRESS_RE, PUZZLE_160_ADDRESS, TEST_PUZZLE_40_ADDRESS, Paths, hit_pending, human_keys,
                    pretty_sci, load_config, paths, read_jsonl, append_jsonl, redact, to_wsl_path)
from discord_post import post
from publish_stats import publish

PROGRESS_RE = re.compile(r"([\d.]+)\s*MKey/s\s*\(([\d,]+) total\)")
END_MARKER = "Reached end of keyspace"
log = logging.getLogger("ticket")


def setup_logging(logs_dir) -> None:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    log.setLevel(logging.INFO)
    fh = logging.FileHandler(logs_dir / f"run-{stamp}.log", encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if sys.stdout is not None:  # pythonw has no console
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        log.addHandler(sh)


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def limit_gpu_power(cfg: dict):
    """Lower the GPU power limit for the run if allowed. Returns a restore function."""
    pct = cfg.get("gpu_power_limit_percent")
    if not pct:
        return lambda: None
    if not is_admin():
        log.info("GPU power limit: skipped (needs an elevated task).")
        return lambda: None
    q = subprocess.run(["nvidia-smi", "--query-gpu=power.limit,power.default_limit",
                        "--format=csv,noheader,nounits"], capture_output=True, text=True)
    try:
        current, default = (float(x) for x in q.stdout.strip().splitlines()[0].split(","))
    except Exception:
        log.info("GPU power limit: couldn't read limits, skipped.")
        return lambda: None
    target = round(default * pct / 100)
    r = subprocess.run(["nvidia-smi", "-pl", str(target)], capture_output=True, text=True)
    if r.returncode != 0:
        log.info("GPU power limit: nvidia-smi refused, skipped.")
        return lambda: None
    log.info(f"GPU power limit: {current:.0f} W -> {target} W for the run.")

    def restore():
        subprocess.run(["nvidia-smi", "-pl", str(round(current))], capture_output=True)
        log.info(f"GPU power limit restored to {current:.0f} W.")
    return restore


def build_command(cfg: dict, chunk: dict, found_file) -> list[str]:
    values = {
        "solver_exe": cfg["solver_exe"],
        "address": cfg["address"],
        "start_hex": chunk["start_hex"],
        "count_hex": f"{chunk['keys']:x}",
        "found_file": str(found_file),
        "found_file_wsl": to_wsl_path(found_file),
        "timeout_seconds": str(cfg["minutes_per_day"] * 60),
    }
    cmd = [a.format(**values) for a in cfg["solver_cmd"]]
    # Hard rule: the solver gets exactly one target, and it's the allowed address.
    targets = [a for a in cmd if ADDRESS_RE.match(a)]
    allowed = TEST_PUZZLE_40_ADDRESS if cfg.get("test_mode") else PUZZLE_160_ADDRESS
    if targets != [allowed]:
        raise SystemExit("Refusing to run: solver command must target only the puzzle address.")
    return cmd


def run_solver(cfg: dict, chunk: dict, found_file) -> dict:
    cmd = build_command(cfg, chunk, found_file)
    budget = cfg["minutes_per_day"] * 60
    hard_stop = budget + cfg.get("grace_seconds", 300)
    log.info(f"Solver start: {human_keys(chunk['keys'])} keys, budget {budget // 60} min.")
    started = time.monotonic()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    killed = threading.Event()

    def stopper():
        try:
            proc.wait(timeout=hard_stop)
        except subprocess.TimeoutExpired:
            killed.set()
            proc.kill()
    threading.Thread(target=stopper, daemon=True).start()

    last_total, last_mkeys, done, errors = 0, 0.0, False, []
    buf = ""

    def scan(line: str) -> None:
        # Never echo raw solver output. Parse numbers; keep only redacted error lines.
        # Checks are independent: BitCrack prints "Reached end of keyspace" on the
        # same line as the last progress update. ("[Info] Done" only ends start-up.)
        nonlocal last_total, last_mkeys, done
        m = PROGRESS_RE.search(line)
        if m:
            last_mkeys, last_total = float(m.group(1)), int(m.group(2).replace(",", ""))
        if END_MARKER in line:
            done = True
        if "rror" in line:
            errors.append(redact(line.strip())[:300])

    while True:
        data = proc.stdout.read1(4096) if hasattr(proc.stdout, "read1") else proc.stdout.read(4096)
        if not data:
            break
        buf += data.decode("utf-8", "replace")
        parts = re.split(r"[\r\n]", buf)
        buf = parts.pop()
        for line in parts:
            scan(line)
    scan(buf)
    code = proc.wait()
    seconds = round(time.monotonic() - started)
    # The whole chunk counts only when BitCrack says it reached the end; otherwise only
    # what it last reported (that lags the true count by up to one batch).
    keys = chunk["keys"] if done else min(last_total, chunk["keys"])
    status = "done" if done else ("killed" if killed.is_set() else ("timeout" if keys else "error"))
    for e in errors[:5]:
        log.warning(f"solver: {e}")
    log.info(f"Solver end: status={status} exit={code} keys={keys:,} in {seconds}s "
             f"(last reported {last_mkeys:.0f} MKey/s).")
    return {"status": status, "keys": keys, "seconds": seconds,
            "keys_per_second": round(keys / seconds) if seconds else 0}


def alert_owner(p: Paths, text: str, test: bool) -> None:
    """Tell only the person at this PC. Never the key: just that the key file exists and where.

    Writes POSSIBLE_HIT_READ_ME.txt next to the key file, then (real runs only) pops a
    message box from a detached process, so the scheduled task can still end.
    """
    p.alert.write_text(text + "\n", encoding="utf-8")
    if test:
        return  # the self-test checks the file; no pop-up during tests
    show_message_box("Puzzle Ticket: possible hit", text)


def show_message_box(title: str, text: str, warning: bool = True) -> None:
    # Warning: MB_ICONWARNING | MB_SETFOREGROUND | MB_TOPMOST | MB_SYSTEMMODAL. Daily: MB_ICONINFORMATION | MB_TOPMOST.
    flags = (0x30 | 0x10000 | 0x40000 | 0x1000) if warning else (0x40 | 0x40000)
    code = f"import ctypes, sys; ctypes.windll.user32.MessageBoxW(0, sys.argv[1], sys.argv[2], {flags})"
    exe = sys.executable
    pyw = exe.replace("python.exe", "pythonw.exe")  # no console window; under the task it's pythonw already
    try:
        subprocess.Popen([pyw if os.path.exists(pyw) else exe, "-c", code, text, title], close_fds=True,
                         creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                         | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    except OSError:
        log.warning("Couldn't show the local alert window; see the alert file.")


def handle_possible_hit(cfg: dict, p: Paths, day: int, run: dict, started_utc: str, ended_utc: str,
                        test: bool) -> int:
    """The win case. Everything here stays on this PC.

    - The key stays where the solver wrote it: p.found, in the private folder outside the repo.
      Nothing here opens, reads, prints, logs or posts it.
    - HIT.lock (local, gitignored state/) stops every later run, stats write, push and post.
    - No stats.json, no git, no Discord: the public stats stay at the last normal night.
    - The run log and log file (both local, gitignored) say only "possible hit".
    - One local alert for the owner.
    """
    p.lock.write_text(f"Possible hit at {ended_utc}. The key file is in the private folder, outside the repo. "
                      "Don't share it, don't publish, don't run again until checked.\n", encoding="utf-8")
    append_jsonl(p.runs, {"day": day, "status": "possible_hit", "started_utc": started_utc,
                          "ended_utc": ended_utc, "keys": "0", "seconds": run["seconds"],
                          "keys_per_second": run["keys_per_second"]})
    log.warning("POSSIBLE HIT. Key file written locally. Nothing published or posted. No further runs.")
    alert_owner(p, f"Possible hit on Puzzle #{cfg['puzzle']} at {ended_utc} (UTC).\n\n"
                   f"The key file is {p.found}\n\n"
                   "Nothing was published or posted. Don't share the key or this file, and don't start "
                   "another run. Check it offline.", test)
    return 2


def summary_message(cfg: dict, day: int, run: dict, total: int, range_size: int) -> str:
    minutes = round(run["seconds"] / 60)
    url = cfg["discord"].get("page_url", "")
    return (f"🎟️ Day {day} ticket for Bitcoin Puzzle #{cfg['puzzle']} ({cfg['website']['prize_btc']} BTC): "
            f"checked {human_keys(run['keys'])} keys in {minutes} min. No luck.\n"
            f"Total so far: {human_keys(total)} keys = {pretty_sci(total / range_size * 100)}% of the range. "
            f"Today's odds were about 1 in {pretty_sci(range_size / run['keys'])}."
            + (f"\n{url}" if url else ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--discord-dry-run", action="store_true", help="print Discord messages instead of posting")
    ap.add_argument("--no-publish", action="store_true")
    ap.add_argument("--test-alert", action="store_true", help="show the local alert window once, with a test text")
    args = ap.parse_args()

    if args.test_alert:
        show_message_box("Puzzle Ticket: test alert", "Test only. This is the window you'd see on a possible hit.")
        return 0

    cfg = load_config(args.config)
    p = paths(cfg)
    setup_logging(p.logs)
    test = bool(cfg.get("test_mode"))
    dry = args.discord_dry_run or test  # tests never post for real

    if hit_pending(p):
        p.lock.touch()
        log.error("HIT.lock / key file present: not running. Check the key offline, then follow the README.")
        return 3

    runs = read_jsonl(p.runs)
    day = sum(1 for r in runs if int(r.get("keys", "0")) > 0) + 1
    chunk = pick_chunk(cfg, read_jsonl(p.covered))
    reserve(cfg, chunk, day)
    started_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

    restore = limit_gpu_power(cfg)
    try:
        run = run_solver(cfg, chunk, p.found)
    finally:
        restore()
    ended_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if p.found.exists() and p.found.stat().st_size > 0:
        return handle_possible_hit(cfg, p, day, run, started_utc, ended_utc, test)

    append_jsonl(p.runs, {"day": day, "status": run["status"], "started_utc": started_utc,
                          "ended_utc": ended_utc, "keys": str(run["keys"]), "seconds": run["seconds"],
                          "keys_per_second": run["keys_per_second"]})
    if run["keys"] == 0:
        log.error("Solver checked no keys today.")
        post("🎟️ Puzzle Ticket: today's run failed before checking any keys. I'll look into it.", cfg, dry_run=dry)
        daily_popup(cfg, test, f"Day {day} failed before checking any keys (solver status: {run['status']}).\n"
                               "Nothing was published. See the newest log in state\\logs.")
        return 1

    stats_result = publish(cfg) if not args.no_publish else "not published (--no-publish)"
    log.info(f"Stats: {stats_result}")
    lo, hi = int(cfg["range_start_hex"], 16), int(cfg["range_end_hex"], 16)
    total = sum(int(r["keys"]) for r in read_jsonl(p.runs))
    msg = summary_message(cfg, day, run, total, hi - lo + 1)
    sent = post(msg, cfg, dry_run=dry)
    log.info(f"Discord: {'posted' if sent else 'not posted'}.")
    daily_popup(cfg, test, f"Day {day}: checked {human_keys(run['keys'])} keys in {round(run['seconds'] / 60)} min. "
                           f"No luck.\nTotal so far: {human_keys(total)} keys.\n\n"
                           f"Website: {stats_result}\nDiscord: {'posted' if sent else 'not posted'}")
    return 0


def daily_popup(cfg: dict, test: bool, text: str) -> None:
    """The morning-after window on this PC ("local_alert": {"daily_popup": false} in config turns it off)."""
    if test or not cfg.get("local_alert", {}).get("daily_popup", True):
        return
    show_message_box("Puzzle Ticket", text, warning=False)


if __name__ == "__main__":
    sys.exit(main())
