"""Self-test of the whole pipeline, with the win case (a found key) checked end to end.

  python tests/selftest.py          fake solver "finds" a random key: proves a hit never leaks (no GPU)
  python tests/selftest.py --gpu    also real cuBitCrack on solved Puzzle #40 (~3 min)

Checks on a hit:
  - exit code 2; the key file is written, and it sits in the private folder OUTSIDE the repo
  - the key is not in console output, log files, the run log, HIT.lock or the local alert
  - HIT.lock is written and the next run refuses (exit 3)
  - stats.json is byte-for-byte unchanged, git HEAD and `git status` are unchanged
  - nothing for Discord at all (not even a dry-run line)
  - "spy" run: run_ticket.main() in-process with publish(), post(), every git call and
    urlopen() replaced by recorders. None of them may be called.
Afterwards the key file, the private test folder and the test state are deleted.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from common import ALERT_FILE_NAME, FOUND_FILE_NAME  # noqa: E402

PRIVATE_TEST_ROOT = ROOT.parent / "PuzzleTicket-selftest-private"
failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def file_digest(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def git_snapshot() -> tuple[str, str]:
    def out(*args: str) -> str:
        return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True).stdout
    return out("rev-parse", "HEAD"), out("status", "--porcelain")


def run_ticket(cfg_path: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "src" / "run_ticket.py"), "--config", str(cfg_path)],
                          capture_output=True, text=True, env=env, cwd=ROOT, encoding="utf-8", errors="replace")


def prepare(name: str, cfg: dict) -> tuple[Path, Path, Path]:
    state = ROOT / cfg["state_dir"]
    private = Path(cfg["test_private_dir"])
    for d in (state, private):
        shutil.rmtree(d, ignore_errors=True)
    state.mkdir(parents=True)
    cfg_path = state / "config.selftest.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(f"--- {name}")
    return state, private, cfg_path


def cleanup(name: str, state: Path, private: Path) -> None:
    shutil.rmtree(private, ignore_errors=True)
    shutil.rmtree(state, ignore_errors=True)
    check(not private.exists() and not state.exists(), f"{name}: key file, private test folder and test state deleted")


def scenario(name: str, cfg: dict, key_hex: str | None, env: dict, expected_sha: str | None) -> None:
    state, private, cfg_path = prepare(name, cfg)
    found = private / FOUND_FILE_NAME
    stats_before = file_digest(ROOT / "stats.json")
    git_before = git_snapshot()
    try:
        r = run_ticket(cfg_path, env)
        console = r.stdout + r.stderr
        check(r.returncode == 2, f"{name}: run reports a possible hit (exit {r.returncode})")
        check(found.exists() and found.stat().st_size > 0, f"{name}: key file written")
        check(ROOT not in found.resolve().parents, f"{name}: key file is outside the repo ({found.parent.name})")
        found_key = found.read_text(encoding="utf-8").split()[1].lower().lstrip("0") if found.exists() else ""
        if expected_sha:
            check(hashlib.sha256(found_key.encode()).hexdigest() == expected_sha,
                  f"{name}: found key matches the known #40 key (compared by hash)")
        leak_keys = [k for k in {found_key, (key_hex or "").lower().lstrip("0")} if k]

        def leaks(text: str) -> bool:
            t = text.lower()
            return any(k in t or k.zfill(64) in t for k in leak_keys)

        check(not leaks(console), f"{name}: key not in console output")
        logs_text = "".join(p.read_text(encoding="utf-8") for p in (state / "logs").glob("*.log"))
        check(not leaks(logs_text), f"{name}: key not in log files")
        runs_text = (state / "runs.jsonl").read_text(encoding="utf-8") if (state / "runs.jsonl").exists() else ""
        check(not leaks(runs_text), f"{name}: key not in run log")
        lock = state / "HIT.lock"
        check(lock.exists() and not leaks(lock.read_text(encoding="utf-8")), f"{name}: HIT.lock written, no key in it")
        alert = private / ALERT_FILE_NAME
        check(alert.exists() and not leaks(alert.read_text(encoding="utf-8")),
              f"{name}: local alert written, no key in it")
        check(file_digest(ROOT / "stats.json") == stats_before, f"{name}: stats.json unchanged")
        check(git_snapshot() == git_before, f"{name}: git HEAD and git status unchanged")
        check(not any("discord" in line.lower() for line in console.splitlines()),
              f"{name}: nothing for Discord, not even a dry run")
        r2 = run_ticket(cfg_path, env)
        check(r2.returncode == 3, f"{name}: next run refuses while the hit is pending (exit {r2.returncode})")
    finally:
        cleanup(name, state, private)


def spy_scenario(cfg: dict, key_hex: str) -> None:
    """Run run_ticket.main() in this process with every way out replaced by a recorder."""
    name = "spy run"
    state, private, cfg_path = prepare(name, cfg)
    os.environ["FAKE_KEY"] = key_hex
    import discord_post
    import publish_stats
    import run_ticket
    calls: list[str] = []
    run_ticket.publish = lambda *a, **k: calls.append("publish")
    run_ticket.post = lambda *a, **k: calls.append("post")
    discord_post.urllib.request.urlopen = lambda *a, **k: calls.append("urlopen")
    publish_stats.git = lambda *a, **k: calls.append("git " + " ".join(a))
    stats_before = file_digest(ROOT / "stats.json")
    git_before = git_snapshot()
    argv = sys.argv
    try:
        sys.argv = ["run_ticket.py", "--config", str(cfg_path)]
        code = run_ticket.main()
        check(code == 2, f"{name}: possible hit (exit {code})")
        check(calls == [], f"{name}: no publish, Discord post, network call or git command ({calls or 'none'})")
        check(file_digest(ROOT / "stats.json") == stats_before, f"{name}: stats.json unchanged")
        check(git_snapshot() == git_before, f"{name}: git HEAD and git status unchanged")
    finally:
        sys.argv = argv
        for h in list(run_ticket.log.handlers):  # release the log file so the state folder can go
            h.close()
            run_ticket.log.removeHandler(h)
        cleanup(name, state, private)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", action="store_true", help="also run real cuBitCrack on Puzzle #40")
    args = ap.parse_args()
    base = json.loads((ROOT / "config.test.json").read_text(encoding="utf-8"))
    fake_cmd = [sys.executable, str(ROOT / "tests" / "fake_solver.py"),
                "--keyspace", "{start_hex}:+{count_hex}", "-o", "{found_file}", "{address}"]

    fake_key = secrets.token_hex(32)
    fake = dict(base, state_dir="test_state/fake", test_private_dir=str(PRIVATE_TEST_ROOT / "fake"),
                solver_cmd=fake_cmd)
    scenario("fake solver", fake, fake_key, dict(os.environ, FAKE_KEY=fake_key), None)

    spy = dict(base, state_dir="test_state/spy", test_private_dir=str(PRIVATE_TEST_ROOT / "spy"), solver_cmd=fake_cmd)
    spy_scenario(spy, secrets.token_hex(32))

    if args.gpu:
        real = dict(base, state_dir="test_state/gpu", test_private_dir=str(PRIVATE_TEST_ROOT / "gpu"))
        scenario("cuBitCrack on #40", real, None, dict(os.environ), base["expected_key_sha256"])

    shutil.rmtree(ROOT / "test_state", ignore_errors=True)
    shutil.rmtree(PRIVATE_TEST_ROOT, ignore_errors=True)
    print("\nALL PASSED" if not failures else f"\n{len(failures)} FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
