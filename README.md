# Daily Puzzle Ticket

Once a day my RTX 4090 spends one hour checking a random, never-repeated slice of
**Bitcoin Puzzle #160**: the 2015 open puzzle challenge, 16 BTC prize, address
`1NBC8uXJy1GiJ6drkiZa1WuKn51ps7EPTv`, keys between 2^159 and 2^160-1.

It's a lottery ticket and a GPU experiment, not a plan. One hour checks about
11 trillion keys. The range holds 7.3×10^47. The odds of a hit on any day are
about 1 in 6×10^34. Results go to Discord and to
[superzydanofficial.com/ai-lab/puzzle-ticket](https://superzydanofficial.com/ai-lab/puzzle-ticket).

## How it works

| File | Job |
|---|---|
| `config.json` | puzzle, address, range, `minutes_per_day`, `keys_per_second_estimate`, `solver_cmd`, website + Discord settings |
| `src/chunk_picker.py` | picks a random chunk sized to what the GPU does in the daily budget, records it before the run, never repeats one |
| `src/run_ticket.py` | the daily run: chunk, solver for the time budget, log, stats, Discord |
| `src/publish_stats.py` | writes `stats.json` (day, keys last run, total keys, coverage %, last run, last 30 runs) and pushes **only** that file |
| `src/discord_post.py` | posts through the webhook in the `PUZZLE_DISCORD_WEBHOOK` env var |
| `tests/selftest.py` | proves the hit path never leaks a key; `--gpu` runs the real solver on solved Puzzle #40 |
| `tools/build_bitcrack_wsl.sh` | builds cuBitCrack for the 4090 from the official source |
| `tools/install_task.ps1` | daily 3:00 AM scheduled task |

## Solver

[BitCrack](https://github.com/brichard19/BitCrack) by brichard19, built from its
official source. The 2020 release binaries don't run on a 40-series card
(cuBitCrack needs the CUDA 10.1 runtime, clBitCrack's OpenCL kernel no longer
compiles on current drivers), so `tools/build_bitcrack_wsl.sh` builds cuBitCrack in
WSL with CUDA 12.4 for compute 8.9. Measured: 3.18 GKey/s with `-b 128 -t 256 -p 1024`.

Put the binary's WSL path in `config.local.json` (gitignored, see
`config.local.example.json`).

## Safety rules (enforced in code)

- Only the Puzzle #160 address can be targeted. The config and the final solver
  command are both checked, and anything else is refused. The self-test may only use
  the solved #40 address.
- A found key goes only to `FOUND_KEY_DO_NOT_SHARE.txt` (gitignored), written by the
  solver. The scripts never read it, print it, post it or publish it. Solver output is
  never echoed, and anything posted or logged has long hex strings stripped.
- On a possible hit: `state/HIT.lock` is written, stats aren't published, Discord gets
  only "possible hit, checking offline", and no further run starts until the lock is
  removed by hand.
- Nothing here builds or broadcasts a transaction.
- `state/covered.jsonl` (the chunk ranges) stays local. The daily push commits
  `stats.json` and nothing else.

## Run it

```powershell
python tests\selftest.py --gpu       # ~3 min, must say ALL PASSED
python src\chunk_picker.py           # shows today's chunk size
python src\run_ticket.py             # one real ticket
powershell -ExecutionPolicy Bypass -File tools\install_task.ps1
```
