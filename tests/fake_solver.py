"""Stand-in for cuBitCrack in the self-test: pretends to find a key.

It writes the key from FAKE_KEY to the -o file like BitCrack does, and also leaks
it into its own output (progress and an error line) so the self-test can prove
run_ticket never echoes solver output.
"""
import os
import sys
import time

args = sys.argv[1:]
out = args[args.index("-o") + 1]
address = args[-1]
key = os.environ["FAKE_KEY"]
print(f"[Info] Starting at: {key}", flush=True)
print("FAKE GPU | 1 target 3000.00 MKey/s (3,000,000,000 total) [00:00:01]\r", end="", flush=True)
print(f"\nError: pretend failure mentioning {key}", flush=True)
time.sleep(0.5)
with open(out, "a", encoding="utf-8") as f:
    f.write(f"{address} {key} 02{'ab' * 32}\n")
print(f"[Info] Found key for address '{address}'. Written to '{out}'", flush=True)
