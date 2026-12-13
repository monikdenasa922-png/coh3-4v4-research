# -*- coding: utf-8 -*-
"""Step 1: pull the 4v4 automatch matches (matchtype_id = 23) out of each day's raw json and store them as a
table with one row per player record, without player names or aliases; also record the number of matches per
mode in every file. Reads only the raw files already downloaded to local disk; no network access.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/matchmaking_status/01_extract.py
Reads data/raw/ (2026-10-29 to 2026-11-18; the downloaded range stops on 11-17, so the file for 11-18 is
recorded as missing) and writes data/work/matchmaking_status/.
"""
import csv
import datetime as dt
import gzip
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

RAW = C.RAW
WORK = C.WORK
os.makedirs(WORK, exist_ok=True)

UTC = dt.timezone.utc
FIRST = int(dt.datetime(2026, 10, 29, tzinfo=UTC).timestamp())
LAST = int(dt.datetime(2026, 11, 18, tzinfo=UTC).timestamp())
MT_4V4 = 23

COLS = ["file_day", "match_id", "startgametime", "completiontime", "mapname", "maxplayers",
        "n_reports", "slot", "profile_id", "teamid", "race_id", "resulttype", "country",
        "region", "oldrating", "newrating", "wins", "losses", "streak"]


def nz(v):
    return "" if v is None else v


out_path = os.path.join(WORK, "players_4v4.csv.gz")
stat_path = os.path.join(WORK, "file_stats.csv")
stats = []
with gzip.open(out_path + ".part", "wt", compresslevel=6, encoding="utf-8", newline="") as gz:
    w = csv.writer(gz)
    w.writerow(COLS)
    for ts in range(FIRST, LAST + 1, 86400):
        day = dt.datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d")
        path = os.path.join(RAW, f"matches-{ts}.json.gz")
        if not os.path.exists(path):
            stats.append([day, ts, "missing", "", "", "", ""])
            print(day, "file not found", flush=True)
            continue
        with gzip.open(path, "rb") as f:
            data = json.load(f)
        matches = data["matches"]
        n23 = 0
        smin, smax = None, None
        buf = []
        for m in matches:
            if m.get("matchtype_id") != MT_4V4:
                continue
            n23 += 1
            st = m.get("startgametime")
            if st is not None:
                smin = st if smin is None else min(smin, st)
                smax = st if smax is None else max(smax, st)
            reps = m.get("matchhistoryreportresults") or []
            head = [day, m["id"], nz(st), nz(m.get("completiontime")), m.get("mapname", ""),
                    nz(m.get("maxplayers")), len(reps)]
            for i, p in enumerate(reps):
                prof = p.get("profile") or {}
                mm = p.get("matchhistorymember") or {}
                buf.append(head + [i, nz(p.get("profile_id")), nz(p.get("teamid")),
                                   nz(p.get("race_id")), nz(p.get("resulttype")),
                                   nz(prof.get("country")), nz(prof.get("leaderboardregion_id")),
                                   nz(mm.get("oldrating")), nz(mm.get("newrating")),
                                   nz(mm.get("wins")), nz(mm.get("losses")), nz(mm.get("streak"))])
        w.writerows(buf)
        stats.append([day, ts, "ok", len(matches), n23, nz(smin), nz(smax)])
        print(f"{day}: {len(matches)} matches in all modes, {n23} 4v4 automatch matches", flush=True)
        del data, matches, buf
os.replace(out_path + ".part", out_path)
with open(stat_path, "w", encoding="utf-8", newline="") as f:
    w = csv.writer(f)
    w.writerow(["file_day", "file_ts", "status", "n_matches_all_modes", "n_matchtype23",
                "min_startgametime", "max_startgametime"])
    w.writerows(stats)
print("done")
