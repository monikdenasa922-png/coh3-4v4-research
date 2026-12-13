# -*- coding: utf-8 -*-
"""Check: Axis win rate by number of Wehrmacht players in patch 2.2.5, against the figures on the coh3stats site.
Computed from the match table. A row agrees when the win rate differs by at most 1 point and the number of
matches by at most 10%.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/open_data/04_check_against_site.py
Writes output/data_checks/check_v2.2.5_against_site.csv.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd

from common import wilson

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

SITE = {0: (52.7, 6143), 1: (52.5, 35152), 2: (51.4, 78407), 3: (48.9, 69989), 4: (45.5, 24037)}

t = pd.read_csv(P.MATCH_TABLE.format(mode="4v4"),
                usecols=["patch", "n_wehrmacht", "axis_win", "start_utc"], dtype={"patch": str})
t = t[t["patch"] == "v2.2.5"]
print("2.2.5 matches:", len(t), " date range:", t["start_utc"].min(), "~", t["start_utc"].max(),
      " days:", t["start_utc"].str[:10].nunique())
rows = []
ok_all = True
for k in range(5):
    g = t[t["n_wehrmacht"] == k]
    n, w = len(g), int(g["axis_win"].sum())
    p, lo, hi = wilson(w, n)
    sp, sn = SITE[k]
    dp = 100 * p - sp
    dn = 100 * (n - sn) / sn
    ok = abs(dp) <= 1.0 and abs(dn) <= 10.0
    ok_all &= ok
    rows.append({"n_wehrmacht": k, "n_matches_here": n, "n_matches_site": sn, "n_matches_diff_pct": round(dn, 2),
                 "axis_win_rate_pct": round(100 * p, 2), "ci_lo_pct": round(100 * lo, 2),
                 "ci_hi_pct": round(100 * hi, 2), "axis_win_rate_site_pct": sp, "win_rate_diff_pts": round(dp, 2),
                 "agrees": "yes" if ok else "no"})
r = pd.DataFrame(rows)
tot_n, tot_site = r["n_matches_here"].sum(), r["n_matches_site"].sum()
print(r.to_string(index=False))
print(f"Total matches: here {tot_n}, site {tot_site}, difference {100 * (tot_n - tot_site) / tot_site:.2f}%")
print("Result:", "all rows agree" if ok_all else "some rows do not agree")
r.to_csv(os.path.join(P.out_dir("data_checks"), "check_v2.2.5_against_site.csv"), index=False, encoding="utf-8-sig")
sys.exit(0 if ok_all else 3)
