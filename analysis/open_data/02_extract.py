# -*- coding: utf-8 -*-
"""Turn each day's raw json into a slim table (csv.gz), one row per player record (no player names).
Dates that have already been extracted are skipped.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/open_data/02_extract.py
Reads data/raw/matches-*.json.gz, writes data/daily/players-*.csv.gz.
"""
import csv
import glob
import gzip
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

RAW = P.RAW
MID = P.DAILY
os.makedirs(MID, exist_ok=True)

COLS = ["match_id", "matchtype_id", "mapname", "startgametime", "completiontime",
        "n_reports", "slot", "profile_id", "teamid", "race_id", "resulttype",
        "country", "oldrating", "newrating", "wins", "losses"]


def nz(v):
    return "" if v is None else v


files = sorted(glob.glob(os.path.join(RAW, "matches-*.json.gz")))
done = 0
for path in files:
    ts = re.search(r"matches-(\d+)\.json\.gz$", path).group(1)
    out = os.path.join(MID, f"players-{ts}.csv.gz")
    if os.path.exists(out):
        continue
    with gzip.open(path, "rb") as f:
        data = json.load(f)
    matches = data["matches"]
    tmp = out + ".part"
    with gzip.open(tmp, "wt", compresslevel=6, encoding="utf-8", newline="") as gz:
        w = csv.writer(gz)
        w.writerow(COLS)
        buf = []
        for m in matches:
            reps = m.get("matchhistoryreportresults") or []
            head = [m["id"], m["matchtype_id"], m.get("mapname", ""),
                    m.get("startgametime", ""), m.get("completiontime", ""), len(reps)]
            for i, p in enumerate(reps):
                prof = p.get("profile") or {}
                mm = p.get("matchhistorymember") or {}
                buf.append(head + [i, p.get("profile_id", ""), nz(p.get("teamid")),
                                   nz(p.get("race_id")), nz(p.get("resulttype")),
                                   nz(prof.get("country")), nz(mm.get("oldrating")),
                                   nz(mm.get("newrating")), nz(mm.get("wins")),
                                   nz(mm.get("losses"))])
        w.writerows(buf)
    os.replace(tmp, out)
    done += 1
    print(f"{ts}: {len(matches)} matches, {len(buf)} player records", flush=True)
print("newly extracted", done, "days; total", len(glob.glob(os.path.join(MID, 'players-*.csv.gz'))), "days")
