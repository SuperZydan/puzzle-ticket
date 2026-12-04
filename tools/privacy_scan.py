"""Privacy gate before pushing this repo anywhere public.

Private words, one per line (real name, city, employer, family names, usernames), from
private_words.local.txt (gitignored) and/or any other list you already keep:

    python tools/privacy_scan.py
    python tools/privacy_scan.py --words <path-to-another-list.txt>   (repeatable)

It checks every commit (added and removed lines, file names, messages, author/committer)
across all branches, case-insensitive, plus standard patterns: Windows user folders,
email addresses (except GitHub noreply), Discord webhook URLs and common token prefixes.
Hits are printed for you to review; exits 1 on any hit. The words themselves are never printed
except inside a hit line.
"""
import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS_FILE = ROOT / "private_words.local.txt"

STANDARD = {
    "Windows user folder": re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/mnt/[a-z]/Users/|\\AppData\\", re.I),
    # noreply addresses (GitHub's, the Co-Authored-By line) aren't anyone's inbox.
    "email address": re.compile(r"\b(?!noreply@)(?![\w.+-]*\+[\w.-]*@users\.noreply)[\w.+-]+@(?!users\.noreply\.github\.com)"
                                r"[\w-]+\.[\w.-]+"),
    "Discord webhook URL": re.compile(r"discord(app)?\.com/api/webhooks/", re.I),
    "token prefix": re.compile(r"\b(ghp_|gho_|github_pat_|xox[abp]-|sk-[A-Za-z0-9]{20}|AKIA[0-9A-Z]{16})"),
}


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def load_words(files: list[Path]) -> list[str]:
    words: list[str] = []
    for f in files:
        if not f.exists():
            sys.exit(f"Words file not found: {f.name}")
        words += [w.strip() for w in f.read_text(encoding="utf-8-sig").splitlines()
                  if w.strip() and not w.strip().startswith("#")]
    return list(dict.fromkeys(words))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--words", action="append", type=Path, default=[],
                    help="another private-words file (one per line); repeatable")
    args = ap.parse_args()
    files = ([WORDS_FILE] if WORDS_FILE.exists() else []) + args.words
    if not files:
        sys.exit(f"Create {WORDS_FILE.name} (one private word per line) or pass --words <file>.")
    if "private_words.local.txt" in git("ls-files"):
        sys.exit("private_words.local.txt is tracked by git! Remove it from the index first.")
    words = load_words(files)
    if not words:
        sys.exit("The words files are empty.")

    history = git("log", "--all", "-p", "--format=COMMIT %h%nAUTHOR %an <%ae>%nCOMMITTER %cn <%ce>%nMSG %s%n%b")
    commit, current = "?", ""
    hits = []
    for line in history.splitlines():
        if line.startswith("COMMIT "):
            commit, current = line.split()[1], ""
        elif line.startswith("diff --git "):
            current = line.split(" b/", 1)[-1]
        low = line.lower()
        for w in words:
            if w.lower() in low:
                hits.append(f"{commit}: private word: {line.strip()[:160]}")
        if current == "tools/privacy_scan.py":
            continue  # its own patterns would match themselves
        for label, rx in STANDARD.items():
            if rx.search(line):
                hits.append(f"{commit}: {label}: {line.strip()[:160]}")
    for name in git("log", "--all", "--name-only", "--format=").split():
        for w in words:
            if w.lower() in name.lower():
                hits.append(f"file name: {name}")

    print(f"Checked {len(words)} private words from {len(files)} file(s) plus {len(STANDARD)} standard checks "
          f"across {git('rev-list', '--all', '--count').strip()} commits.")
    if hits:
        print(f"{len(hits)} HIT(S):")
        print("\n".join(dict.fromkeys(hits)))
        sys.exit(1)
    print("No hits.")


if __name__ == "__main__":
    main()
