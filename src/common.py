"""Shared config, paths and safety helpers for Puzzle Ticket."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The only addresses this project may ever target. Anything else is refused.
# #160: checked against btcpuzzle.info and privatekeys.pw on 2026-12-04 (both agree, unsolved).
PUZZLE_160_ADDRESS = "1NBC8uXJy1GiJ6drkiZa1WuKn51ps7EPTv"
# #40: solved in 2015, empty. Used only by the self-test (config with "test_mode": true).
TEST_PUZZLE_40_ADDRESS = "1EeAxcprB2PpCnr34VfZdFrkUWuxyiNEFv"

FOUND_FILE_NAME = "FOUND_KEY_DO_NOT_SHARE.txt"
ALERT_FILE_NAME = "POSSIBLE_HIT_READ_ME.txt"

# A found key goes to a private folder OUTSIDE this repo, so no git command here can ever
# see it. Default: a sibling folder next to the repo. config.local.json may set
# "private_dir" (absolute path); it must not be inside the repo. The self-test uses its own.
DEFAULT_PRIVATE_DIR = ROOT.parent / "PuzzleTicket-private"
DEFAULT_TEST_PRIVATE_DIR = ROOT.parent / "PuzzleTicket-selftest-private"

# Long hex runs could be a private key. Anything we log or post is passed through redact().
_HEX_RUN = re.compile(r"[0-9a-fA-F]{32,}")
# Base58 P2PKH/P2SH addresses and bech32, to check the solver only ever gets one target.
ADDRESS_RE = re.compile(r"^(?:[13][1-9A-HJ-NP-Za-km-z]{25,34}|bc1[02-9ac-hj-np-z]{11,71})$")


def redact(text: str) -> str:
    return _HEX_RUN.sub("[hex]", text)


def looks_secret(text: str) -> bool:
    return bool(_HEX_RUN.search(text))


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in extra.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path: str | Path | None = None) -> dict:
    """Load config.json (or the given file) plus the gitignored config.local.json overrides."""
    cfg_path = Path(path) if path else ROOT / "config.json"
    if not cfg_path.is_absolute():
        cfg_path = ROOT / cfg_path
    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
    local = ROOT / "config.local.json"
    if local.exists():
        overrides = json.loads(local.read_text(encoding="utf-8-sig"))
        # Local overrides may only touch machine-specific settings, never the target.
        for forbidden in ("address", "puzzle", "range_start_hex", "range_end_hex", "test_mode",
                          "test_private_dir"):
            if forbidden in overrides:
                raise SystemExit(f"config.local.json may not set '{forbidden}'")
        cfg = _merge(cfg, overrides)
    validate(cfg)
    return cfg


def validate(cfg: dict) -> None:
    test = bool(cfg.get("test_mode"))
    allowed = TEST_PUZZLE_40_ADDRESS if test else PUZZLE_160_ADDRESS
    if cfg["address"] != allowed:
        raise SystemExit(f"Refusing to run: address is not the {'#40 test' if test else 'Puzzle #160'} address.")
    if not test and cfg["puzzle"] != 160:
        raise SystemExit("Refusing to run: puzzle must be 160.")
    bits = cfg["puzzle"]
    lo, hi = int(cfg["range_start_hex"], 16), int(cfg["range_end_hex"], 16)
    if lo != 2 ** (bits - 1) or hi != 2 ** bits - 1:
        raise SystemExit(f"Range must be 2^{bits - 1} to 2^{bits}-1.")
    if sum("{address}" in a for a in cfg["solver_cmd"]) != 1:
        raise SystemExit("solver_cmd must contain {address} exactly once.")


@dataclass
class Paths:
    state: Path
    covered: Path
    runs: Path
    lock: Path
    private: Path
    found: Path
    alert: Path
    logs: Path
    stats: Path


def private_dir(cfg: dict) -> Path:
    """Where a found key is written: outside the repo, never inside it."""
    if cfg.get("test_mode"):
        p = Path(cfg.get("test_private_dir") or DEFAULT_TEST_PRIVATE_DIR)
    else:
        p = Path(cfg.get("private_dir") or DEFAULT_PRIVATE_DIR)
    p = p.resolve()
    if p == ROOT or ROOT in p.parents:
        raise SystemExit("Refusing to run: the private key folder must be outside the repo.")
    return p


def paths(cfg: dict) -> Paths:
    state = ROOT / cfg.get("state_dir", "state")
    state.mkdir(parents=True, exist_ok=True)
    logs = state / "logs"
    logs.mkdir(exist_ok=True)
    private = private_dir(cfg)
    private.mkdir(parents=True, exist_ok=True)
    return Paths(state=state, covered=state / "covered.jsonl", runs=state / "runs.jsonl",
                 lock=state / "HIT.lock", private=private, found=private / FOUND_FILE_NAME,
                 alert=private / ALERT_FILE_NAME, logs=logs, stats=ROOT / "stats.json")


def hit_pending(p: Paths) -> bool:
    """True while a possible hit hasn't been cleared by hand: nothing may be published or posted."""
    return p.lock.exists() or (p.found.exists() and p.found.stat().st_size > 0)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def append_jsonl(path: Path, row: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def human_keys(n: int) -> str:
    """5_120_000_000_000 -> '5.12 trillion'."""
    for size, word in ((10**15, "quadrillion"), (10**12, "trillion"), (10**9, "billion"), (10**6, "million")):
        if n >= size:
            return f"{n / size:.2f} {word}"
    return f"{n:,}"


def sci(x: float, digits: int = 2) -> str:
    return f"{x:.{digits}e}"


def pretty_sci(x: float, digits: int = 1) -> str:
    """4.1e+36 -> '4.1×10^36' for chat messages."""
    mant, exp = f"{x:.{digits}e}".split("e")
    return f"{mant}×10^{int(exp)}"


def to_wsl_path(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    if len(s) > 1 and s[1] == ":":
        return f"/mnt/{s[0].lower()}{s[2:]}"
    return s
