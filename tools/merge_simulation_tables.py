# -*- coding: utf-8 -*-
"""Put the tables of the strict-preset run and the default-preset run into one set, as in results/simulation/.
把严格档和默认档两次模拟的表合并成一套（和 results/simulation/ 的排法一样）。

Usage (from the repository root, after both simulate.py runs):
  python tools/merge_simulation_tables.py

Reads output/simulation/strict/*.csv and output/simulation/default/*.csv, writes output/simulation/*.csv.
Row order: the real matches ("actual"), then the strict preset, then the default preset and its variants.
"""
import csv
import io
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(os.path.abspath(os.environ.get("COH3_OUTPUT_DIR") or os.path.join(REPO, "output")), "simulation")
TABLES = ["overview.csv", "players.csv", "relax.csv", "party.csv", "high_tier_wait.csv"]
NOTE = "# Data source: coh3stats.com open data (4v4 automatch, 2026-11-05 to 2026-11-17, UTC)"


def read(path):
    with io.open(path, encoding="utf-8", newline="") as f:
        lines = f.read().replace("\r\n", "\n").split("\n")
    comments = [l for l in lines if l.startswith("#")]
    rows = list(csv.reader(l for l in lines if l and not l.startswith("#")))
    return comments, rows


def main():
    for name in TABLES:
        cs, strict = read(os.path.join(SIM, "strict", name))
        cd, default = read(os.path.join(SIM, "default", name))
        cols = list(default[0]) + [c for c in strict[0] if c not in default[0]]
        as_dict = lambda rows: [dict(zip(rows[0], r)) for r in rows[1:]]
        d_rows, s_rows = as_dict(default), as_dict(strict)
        merged = [r for r in d_rows if r["version"] == "actual"] + \
                 [r for r in s_rows if r["version"] != "actual"] + \
                 [r for r in d_rows if r["version"] != "actual"]
        with io.open(os.path.join(SIM, name), "w", encoding="utf-8", newline="") as f:
            f.write(NOTE + "\n" + cd[-1] + "\n")
            w = csv.DictWriter(f, fieldnames=cols, restval="", lineterminator="\n")
            w.writeheader()
            w.writerows(merged)
        print("wrote", os.path.join("output", "simulation", name), len(merged), "rows")


if __name__ == "__main__":
    main()
