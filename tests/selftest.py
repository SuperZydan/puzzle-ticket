"""Self-test of the whole pipeline, with the hit path checked end to end.

  python tests/selftest.py          fake solver: proves a hit never leaks (no GPU)
  python tests/selftest.py --gpu    real cuBitCrack on solved Puzzle #40 (~3 min)

Checks on a hit: exit code 2, key only in the found file, not in console output,
logs or run log, HIT.lock written and respected, stats.json untouched, the only
Discord text is "possible hit, checking offline" (dry run). Afterwards the found
file and the test state are deleted.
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
from common import FOUND_FILE_NAME, HIT_MESSAGE  # noqa: E402

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failures.append(what)


def file_digest(p: Path) -> str | None:
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def run_ticket(cfg_path: Path, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ROOT / "src" / "run_ticket.py"), "--config", str(cfg_path)],
                          capture_output=True, text=True, env=env, cwd=ROOT, encoding="utf-8", errors="replace")


def scenario(name: str, cfg: dict, key_hex: str | None, env: dict, expected_sha: str | None) -> None:
    state = ROOT / cfg["state_dir"]
    shutil.rmtree(state, ignore_errors=True)
    state.mkdir(parents=True)
    cfg_path = state / "config.selftest.json"
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    stats_before = file_digest(ROOT / "stats.json")
    found = state / FOUND_FILE_NAME
    print(f"--- {name}")
    try:
        r = run_ticket(cfg_path, env)
        console = r.stdout + r.stderr
        check(r.returncode == 2, f"{name}: run reports a possible hit (exit {r.returncode})")
        check(found.exists() and found.stat().st_size > 0, f"{name}: found file written")
        found_key = found.read_text(encoding="utf-8").split()[1].lower().lstrip("0") if found.exists() else ""
        if expected_sha:
            check(hashlib.sha256(found_key.encode()).hexdigest() == expected_sha,
                  f"{name}: found key matches the known #40 key (compared by hash)")
        leak_keys = [k for k in {found_key, (key_hex or "").lower()} if k]
        def leaks(text: str) -> bool:
            t = text.lower()
            return any(k in t or k.zfill(64) in t for k in leak_keys)
        check(not leaks(console), f"{name}: key not in console output")
        logs_text = "".join(p.read_text(encoding="utf-8") for p in (state / "logs").glob("*.log"))
        check(not leaks(logs_text), f"{name}: key not in log files")
        runs_text = (state / "runs.jsonl").read_text(encoding="utf-8") if (state / "runs.jsonl").exists() else ""
        check(not leaks(runs_text), f"{name}: key not in run log")
        check((state / "HIT.lock").exists(), f"{name}: HIT.lock written")
        check(file_digest(ROOT / "stats.json") == stats_before, f"{name}: stats.json untouched")
        dry_lines = [l for l in console.splitlines() if "[discord dry-run]" in l]
        check(dry_lines == [f"[discord dry-run] {HIT_MESSAGE}"],
              f"{name}: only Discord text is '{HIT_MESSAGE}'")
        r2 = run_ticket(cfg_path, env)
        check(r2.returncode == 3, f"{name}: next run refuses while HIT.lock exists (exit {r2.returncode})")
    finally:
        if found.exists():
            found.unlink()
        shutil.rmtree(state, ignore_errors=True)
        check(not found.exists() and not state.exists(), f"{name}: found file and test state deleted")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--gpu", action="store_true", help="also run real cuBitCrack on Puzzle #40")
    args = ap.parse_args()
    base = json.loads((ROOT / "config.test.json").read_text(encoding="utf-8"))

    fake_key = secrets.token_hex(32)
    fake = dict(base, state_dir="test_state/fake",
                solver_cmd=[sys.executable, str(ROOT / "tests" / "fake_solver.py"),
                            "--keyspace", "{start_hex}:+{count_hex}", "-o", "{found_file}", "{address}"])
    scenario("fake solver", fake, fake_key, dict(os.environ, FAKE_KEY=fake_key), None)

    if args.gpu:
        real = dict(base, state_dir="test_state/gpu")
        scenario("cuBitCrack on #40", real, None, dict(os.environ), base["expected_key_sha256"])

    shutil.rmtree(ROOT / "test_state", ignore_errors=True)
    print("\nALL PASSED" if not failures else f"\n{len(failures)} FAILED")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
