"""Pick a random, never-before-used chunk of the puzzle range sized to the daily budget.

Chunks sit on a grid of `chunk_size` inside the range, chosen with a CSPRNG. Every
chunk is written to covered.jsonl *before* the solver starts, and any chunk that
overlaps something already in that file is rejected, so a chunk is never repeated
(even if the speed estimate, and so the chunk size, changes later).

covered.jsonl stays local (gitignored): if a hit ever happened, the hit chunk must
not be public.
"""
from __future__ import annotations

import argparse
import secrets
from datetime import datetime, timezone

from common import append_jsonl, human_keys, load_config, paths, read_jsonl


def chunk_size(cfg: dict) -> int:
    seconds = cfg["minutes_per_day"] * 60
    return int(cfg["keys_per_second_estimate"] * seconds * cfg.get("budget_fill", 0.95))


def covered_intervals(rows: list[dict]) -> list[tuple[int, int]]:
    return [(int(r["start_hex"], 16), int(r["end_hex"], 16)) for r in rows]


def overlaps(start: int, end: int, intervals: list[tuple[int, int]]) -> bool:
    return any(start <= e and s <= end for s, e in intervals)


def pick_chunk(cfg: dict, covered_rows: list[dict]) -> dict:
    lo, hi = int(cfg["range_start_hex"], 16), int(cfg["range_end_hex"], 16)
    total = hi - lo + 1
    size = min(chunk_size(cfg), total)
    if size <= 0:
        raise SystemExit("chunk size is 0: check keys_per_second_estimate and minutes_per_day")
    slots = total // size
    taken = covered_intervals(covered_rows)
    for _ in range(1000):
        start = lo + secrets.randbelow(slots) * size
        end = start + size - 1
        if not overlaps(start, end, taken):
            return {"start": start, "end": end, "keys": size,
                    "start_hex": f"{start:x}", "end_hex": f"{end:x}"}
    raise SystemExit("No unused chunk found (only possible on tiny test ranges).")


def reserve(cfg: dict, chunk: dict, day: int) -> None:
    p = paths(cfg)
    append_jsonl(p.covered, {
        "day": day,
        "start_hex": chunk["start_hex"],
        "end_hex": chunk["end_hex"],
        "keys": str(chunk["keys"]),
        "reserved_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    })


def main() -> None:
    ap = argparse.ArgumentParser(description="Show the daily chunk size and a sample pick (reserves nothing).")
    ap.add_argument("--config")
    args = ap.parse_args()
    cfg = load_config(args.config)
    rows = read_jsonl(paths(cfg).covered)
    c = pick_chunk(cfg, rows)
    print(f"chunk size: {human_keys(c['keys'])} keys ({c['keys']:,}); chunks used so far: {len(rows)}")
    print(f"sample pick (not reserved): {c['start_hex']} .. {c['end_hex']}")


if __name__ == "__main__":
    main()
