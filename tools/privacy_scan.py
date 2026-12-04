"""Privacy gate before pushing this repo anywhere public.

Put one private word or phrase per line in private_words.local.txt (gitignored):
real name, city, employer, family names, usernames. Then:

    python tools/privacy_scan.py

It checks every commit (added lines, file names, messages, author/committer)
plus the files in HEAD, case-insensitive, and exits 1 on any hit.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS_FILE = ROOT / "private_words.local.txt"


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def main() -> None:
    if not WORDS_FILE.exists():
        sys.exit(f"Create {WORDS_FILE.name} first (one private word per line).")
    if "private_words.local.txt" in git("ls-files"):
        sys.exit("private_words.local.txt is tracked by git! Remove it from the index first.")
    words = [w.strip() for w in WORDS_FILE.read_text(encoding="utf-8-sig").splitlines()
             if w.strip() and not w.startswith("#")]
    if not words:
        sys.exit("The words file is empty.")

    history = git("log", "--all", "-p", "--format=COMMIT %h%nAUTHOR %an <%ae>%nCOMMITTER %cn <%ce>%nMSG %s%n%b")
    commit = "?"
    hits = []
    for line in history.splitlines():
        if line.startswith("COMMIT "):
            commit = line.split()[1]
        low = line.lower()
        for w in words:
            if w.lower() in low:
                hits.append(f"{commit}: {line.strip()[:160]}")
    for name in git("log", "--all", "--name-only", "--format=").split():
        for w in words:
            if w.lower() in name.lower():
                hits.append(f"file name: {name}")

    print(f"Checked {len(words)} words across {git('rev-list', '--all', '--count').strip()} commits.")
    if hits:
        print(f"{len(hits)} HIT(S):")
        print("\n".join(dict.fromkeys(hits)))
        sys.exit(1)
    print("No hits.")


if __name__ == "__main__":
    main()
