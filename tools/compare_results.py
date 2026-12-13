# -*- coding: utf-8 -*-
"""Compare the tables the scripts wrote to output/ with the tables committed in results/.
把脚本写到 output/ 的表和仓库里 results/ 的表逐格对比。

Usage (from the repository root):
  python tools/compare_results.py                 every table under results/ (except results/cohdb/)
  python tools/compare_results.py recompute       only results/recompute/

Comment lines (starting with #), the byte-order mark and line endings are ignored; cells are compared as text
first and as numbers second (tolerance 1e-9). Exit code 0 = every compared table has the same data.
"""
import csv
import io
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = os.path.join(REPO, "results")
OUT = os.path.abspath(os.environ.get("COH3_OUTPUT_DIR") or os.path.join(REPO, "output"))
SKIP = {"cohdb"}          # figures quoted from cohdb.com, not produced by the scripts
TOL = 1e-9


def read(path):
    with io.open(path, encoding="utf-8-sig", newline="") as f:
        lines = f.read().replace("\r\n", "\n").split("\n")
    comments = [l.lstrip("﻿") for l in lines if l.lstrip("﻿").startswith("#")]
    body = [l for l in lines if l and not l.lstrip("﻿").startswith("#")]
    return comments, list(csv.reader(body))


def same_cell(a, b):
    if a == b:
        return True
    try:
        return abs(float(a) - float(b)) <= TOL
    except ValueError:
        return False


def compare(rel):
    ref = os.path.join(RESULTS, rel)
    new = os.path.join(OUT, rel)
    if not os.path.exists(new):
        return "NOT PRODUCED", []
    c1, r1 = read(ref)
    c2, r2 = read(new)
    notes = []
    if c1 != c2:
        notes.append("comment lines differ (not data)")
    if r1[0] != r2[0]:
        only_ref = [c for c in r1[0] if c not in r2[0]]
        only_new = [c for c in r2[0] if c not in r1[0]]
        return "COLUMNS DIFFER", notes + [f"only in results: {only_ref}", f"only in output: {only_new}"]
    if len(r1) != len(r2):
        return "ROW COUNT DIFFERS", notes + [f"results {len(r1) - 1} rows, output {len(r2) - 1} rows"]
    width = len(r1[0])
    pad = lambda r: r + [""] * (width - len(r))
    diffs = []
    for i, (a, b) in enumerate(zip(r1[1:], r2[1:]), start=1):
        for j, (x, y) in enumerate(zip(pad(a), pad(b))):
            if not same_cell(x, y):
                diffs.append((i, r1[0][j], x, y))
    if not diffs:
        return "SAME", notes
    if sorted(map(tuple, map(pad, r1[1:]))) == sorted(map(tuple, map(pad, r2[1:]))):
        return "SAME", notes + ["same rows in a different order"]
    notes.append(f"{len(diffs)} cells differ in {len({d[0] for d in diffs})} rows; first ones:")
    for i, col, x, y in diffs[:8]:
        notes.append(f"  row {i} [{col}]: results={x!r} output={y!r}")
    return "DATA DIFFERS", notes


def main():
    only = sys.argv[1:]
    tables = []
    for root, dirs, files in os.walk(RESULTS):
        dirs[:] = sorted(d for d in dirs if d not in SKIP)
        for f in sorted(files):
            if f.endswith(".csv"):
                rel = os.path.relpath(os.path.join(root, f), RESULTS).replace(os.sep, "/")
                if not only or rel.split("/")[0] in only:
                    tables.append(rel)
    bad = 0
    for rel in tables:
        status, notes = compare(rel)
        bad += status != "SAME"
        print(f"{status:18s} {rel}")
        for n in notes:
            print("    " + n)
    print(f"\n{len(tables) - bad} of {len(tables)} tables have the same data as results/.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
