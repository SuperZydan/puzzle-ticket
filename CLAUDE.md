# Daily Puzzle Ticket: notes for Claude Code

Once a night (3:00 AM, only if the PC is on) the RTX 4090 spends one hour checking a
random, never-repeated chunk of Bitcoin Puzzle #160. Results go to `stats.json`
(pushed to this public repo, read by the website's `/lab/puzzle-ticket` page),
to a Discord channel through a webhook, and to a local pop-up. `README.md` covers how
it works; this file covers how to maintain it safely.

Machine-specific details (solver path, WSL toolchain, Discord ids, website files) are
in `CLAUDE.local.md`, which is gitignored. Read it too.

## Hard rules (the owner's words, never relax them)

- "Target ONLY the single Puzzle #160 address. Never scan other wallets."
- "If a key is found, write it only to FOUND_KEY_DO_NOT_SHARE.txt (gitignored). Never
  print it to the console, post it to Discord, put it in stats.json, or push it
  anywhere. On a hit, skip publishing stats.json and post only "possible hit,
  checking offline" to Discord."
  The code has since tightened this: the key file lives in a private folder outside
  the repo, and a hit posts nothing at all (local alert only). Keep the stricter version.
- "Never broadcast a claim transaction. If it ever hits, stop and tell me."

Allowed addresses live only in `src/common.py` (`PUZZLE_160_ADDRESS`, and
`TEST_PUZZLE_40_ADDRESS` for the self-test). Don't add others, don't make the address
configurable from `config.local.json`.

## If there's a possible hit

Signs: `state/HIT.lock` exists, a `POSSIBLE_HIT_READ_ME.txt` window popped up, or
`runs.jsonl` has `"status": "possible_hit"`.

1. Stop. Don't run anything that publishes, posts, commits or pushes.
2. Never open, read, print, cat, copy or hash the key file. Not even to "check it".
3. Tell the owner and wait. Verifying and anything after that is theirs to do, offline.
4. Don't delete `HIT.lock` unless the owner says to.

## Before changing code

- Run `python tests\selftest.py` (must say ALL PASSED). If you touched the solver
  command, parsing or hit handling, also run `python tests\selftest.py --gpu` (~3 min).
- Don't run `src\run_ticket.py` for real during the day without the owner's OK: it
  spends a "day", uses the GPU for an hour, posts to Discord and pushes stats.
- Solver output is never echoed. Anything logged or posted goes through `redact()`;
  `discord_post.py` refuses long hex runs. Keep both.

## Git and the nightly push

- The nightly run commits **only** `stats.json` and refuses to push if
  `origin/main..HEAD` contains any other file. So a local, unpushed code commit makes
  that night's push fail. Either push code commits the same day (with the owner's OK)
  or leave changes uncommitted.
- This repo is public. Privacy gate before every code push: commit locally, run
  `python tools\privacy_scan.py` (it scans every commit, not the working tree; private
  words come from `private_words.local.txt` and/or `--words <list>`, and if no list
  exists, say so), show the owner every hit, and wait for their OK before pushing. Never commit `state/`,
  `config.local.json`, `*.local.*`, logs or screenshots. Stage files by name.
- Never put the owner's real name, location, PC username or personal paths in tracked
  files. Use generic example paths.

## Common jobs

| Job | How |
|---|---|
| Check last night | `state\runs.jsonl` (last line), `state\logs\`, Task Scheduler "PuzzleTicket" last result |
| See tonight's chunk size | `python src\chunk_picker.py` |
| Re-register the task | `powershell -ExecutionPolicy Bypass -File tools\install_task.ps1` |
| Rebuild the solver (driver/CUDA change) | `tools/build_bitcrack_wsl.sh` in WSL, then `selftest.py --gpu` |
| Faster or slower GPU | measure, then update `keys_per_second_estimate` + note in `config.json` |
| Turn off the pop-up | `"local_alert": {"daily_popup": false}` |
| Test the alert window | `python src\run_ticket.py --test-alert` |

`stats.json` field names are read by the website (`lib/puzzle-ticket.ts` in the site
repo). Renaming or removing one breaks the page; add fields instead, and big numbers
stay strings.
