# -*- coding: utf-8 -*-
"""Scan the tracked files for things that must not be published. 发布前检查：仓库里不应出现的内容。

Looks for: absolute local paths, e-mail addresses, Steam ids, key / token / cookie patterns, identifier-like
columns in result tables, and any extra words given on the command line (for example a machine user name or
player names; they are passed at run time so that they are not stored in the repository).
PDF files are only searched in their uncompressed bytes (document properties); their page text is not read.

Usage (from the repository root):
  python tools/check_clean.py
  python tools/check_clean.py --forbid word1,word2 --forbid-file names.txt

Exit code 0 = nothing found.
"""
import csv
import gzip
import io
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PATTERNS = [
    ("absolute path", re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/](?![\\/])|[\\/]Users[\\/]|/home/[a-z]|/mnt/[a-z]/")),
    ("e-mail address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]")),
    ("Steam id", re.compile(r"7656119\d{10}")),
    ("Steam profile link", re.compile(r"steamcommunity\.com/(id|profiles)/", re.I)),
    ("key or token", re.compile(r"sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}"
                                r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}")),
    ("secret assignment", re.compile(r"(api[_-]?key|secret|token|passw(or)?d|cookie|authorization)\s*[:=]\s*['\"][^'\"\s]{8,}['\"]", re.I)),
    ("long opaque string", re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/=_-]{48,}(?![A-Za-z0-9+/=_-])")),
]
ID_COLUMN = re.compile(r"profile|steam|alias|nick|account|statgroup|(^|_)pid($|_)|player_?id|玩家编号|昵称|名字", re.I)
FICTIONAL = {"simulation/sample_data/sample_matches.csv.gz"}      # made-up ids 1..1500, see make_sample.py


def tracked_files():
    try:
        out = subprocess.run(["git", "-C", REPO, "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, check=True).stdout.decode("utf-8")
        return sorted(p for p in out.split("\0") if p)
    except (OSError, subprocess.CalledProcessError):
        found = []
        for root, dirs, files in os.walk(REPO):
            dirs[:] = [d for d in dirs if d not in (".git", "data", "output", "__pycache__", ".venv")]
            found += [os.path.relpath(os.path.join(root, f), REPO).replace(os.sep, "/") for f in files]
        return sorted(found)


def text_of(rel):
    path = os.path.join(REPO, rel)
    raw = gzip.open(path, "rb").read() if rel.endswith(".gz") else open(path, "rb").read()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def main():
    words = []
    args = sys.argv[1:]
    for i, a in enumerate(args):
        if a == "--forbid":
            words += [w for w in args[i + 1].split(",") if w]
        if a == "--forbid-file":
            with io.open(args[i + 1], encoding="utf-8") as f:
                words += [w.strip() for w in f if w.strip()]
    lowered = sorted({w.lower() for w in words})
    hits = 0
    files = tracked_files()
    for rel in files:
        text = text_of(rel)
        if text is None and rel.lower().endswith(".pdf"):
            # Page text in a PDF is compressed and is NOT read here; only the uncompressed bytes (document
            # properties and the like) are searched, as Latin-1 and as UTF-16. Read the report itself before publishing.
            raw = open(os.path.join(REPO, rel), "rb").read()
            views = [raw.decode("latin-1"), raw.decode("utf-16-be", "ignore"), raw.decode("utf-16-le", "ignore")]
            for view in views:
                for label, rx in (PATTERNS[0], PATTERNS[2]):
                    m = re.search(r"[\\/]Users[\\/]\w+", view) if label == "absolute path" else rx.search(view)
                    if m:
                        print(f"{label:20s} {rel}: {m.group(0)[:60]}")
                        hits += 1
                low = view.lower()
                for w in lowered:
                    if w in low:
                        print(f"{'forbidden word':20s} {rel}: {w}")
                        hits += 1
            print(f"PDF (properties only) {rel}")
            continue
        if text is None:
            print(f"BINARY (not scanned)  {rel}")
            hits += 1
            continue
        for n, line in enumerate(text.split("\n"), start=1):
            for label, rx in PATTERNS:
                m = rx.search(line)
                if m and label == "long opaque string" and not (
                        re.search(r"[a-z]", m.group(0)) and re.search(r"[A-Z]", m.group(0)) and re.search(r"\d", m.group(0))):
                    m = None                      # rulers, long identifiers and paths are not secrets
                if m:
                    print(f"{label:20s} {rel}:{n}: {m.group(0)[:60]}")
                    hits += 1
            low = line.lower()
            for w in lowered:
                if w in low:
                    print(f"{'forbidden word':20s} {rel}:{n}: {w}")
                    hits += 1
        if rel.endswith((".csv", ".csv.gz")) and rel not in FICTIONAL:
            body = [l for l in text.split("\n") if l and not l.startswith("#")]
            head = next(csv.reader(body[:1]), [])
            for c in head:
                if ID_COLUMN.search(c):
                    print(f"{'identifier column':20s} {rel}: {c}")
                    hits += 1
    print(f"scanned {len(files)} files, {len(lowered)} extra words; {hits} finding(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
