# -*- coding: utf-8 -*-
"""Analysis B: before / after the matchmaking adjustments of 9 and 13 November 2026, for 4v4 and 3v3.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/open_data/06_before_after.py
Output: output/before_after/before_after.csv (long format; the "table" column tells the sub-tables apart)
  table = by_period: the 6 main periods (11-09 and 11-13 are periods of their own)
  table = by_period_extra: 3 periods cut again at the two jumps seen in the data
  table = by_day, by_4h: to see when the changes happened
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

from common import BAND_NAMES, wilson

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P


# Periods are defined by the match start time (UTC): [from, to). 11-09 and 11-13 are periods of their own.
PERIODS = [
    ("1_10-29_to_11-04_pre_3.0", "2026-10-29 00:00:00", "2026-11-05 00:00:00"),
    ("2_11-05_to_11-08", "2026-11-05 00:00:00", "2026-11-09 00:00:00"),
    ("3_11-09_adjustment_day", "2026-11-09 00:00:00", "2026-11-10 00:00:00"),
    ("4_11-10_to_11-12", "2026-11-10 00:00:00", "2026-11-13 00:00:00"),
    ("5_11-13_adjustment_day", "2026-11-13 00:00:00", "2026-11-14 00:00:00"),
    ("6_from_11-14", "2026-11-14 00:00:00", "2099-01-01 00:00:00"),
]
# Extra: the data show one jump on 11-04 at about 05-06h and one on 11-05 at about 16-17h (3.0 release);
# the transition hour is left out
EXTRA = [
    ("extra_a_10-29_to_11-04_05h", "2026-10-29 00:00:00", "2026-11-04 05:00:00"),
    ("extra_b_11-04_06h_to_11-05_16h", "2026-11-04 06:00:00", "2026-11-05 16:00:00"),
    ("extra_c_11-05_17h_to_11-08_post_3.0", "2026-11-05 17:00:00", "2026-11-09 00:00:00"),
]
MIN_N = 100
rows = []
day_rows = []


def pct(k, n):
    p, lo, hi = wilson(k, n)
    return round(100 * p, 2), round(100 * lo, 2), round(100 * hi, 2)


def metrics(g):
    spread = (g["match_max_rating"] - g["match_min_rating"]).to_numpy()
    ad = g["rating_gap"].abs().to_numpy()
    inner = np.concatenate([g["axis_team_spread"].to_numpy(), g["allies_team_spread"].to_numpy()])
    return spread, ad, inner


for mode, k in (("4v4", 4), ("3v3", 3)):
    t = pd.read_csv(P.MATCH_TABLE.format(mode=mode),
                    usecols=["start_utc", "rating_gap", "match_max_rating", "match_min_rating", "axis_team_spread",
                             "allies_team_spread", "axis_win", "band"], dtype={"band": str})
    t = t[t["start_utc"] >= "2026-10-29"].copy()
    t["date"] = t["start_utc"].str[:10]
    data_end = (pd.Timestamp(t["date"].max()) + pd.Timedelta(days=1))
    st = pd.read_csv(os.path.join(P.OUT, "data_checks", "filter_stats_by_day.csv"))
    st = st[(st["mode"] == mode) & (st["date_utc"] >= "2026-10-29")]
    raw_by_day = dict(zip(st["date_utc"], st["n_all_matches_of_mode"]))
    for table, plist in (("by_period", PERIODS), ("by_period_extra", EXTRA)):
        for pname, a, b in plist:
            p = t[(t["start_utc"] >= a) & (t["start_utc"] < b)]
            nd = (min(pd.Timestamp(b), data_end) - pd.Timestamp(a)).total_seconds() / 86400
            for band in ["ALL"] + BAND_NAMES:
                g = p if band == "ALL" else p[p["band"] == band]
                n = len(g)
                r = {"table": table, "mode": mode, "period": pname, "band": band, "n_days": round(nd, 2),
                     "n_matches": n, "matches_per_day": round(n / nd, 1) if nd else ""}
                if band == "ALL" and table == "by_period":
                    raw_total = sum(v for d, v in raw_by_day.items() if a[:10] <= d < b[:10])
                    r["matches_per_day_incl_filtered"] = round(raw_total / nd, 1) if nd else ""
                if n == 0:
                    r["flag"] = "no_matches"
                    rows.append(r)
                    continue
                spread, ad, inner = metrics(g)
                r["max_minus_min_median"] = round(float(np.median(spread)), 1)
                r["max_minus_min_p90"] = round(float(np.percentile(spread, 90)), 1)
                r["abs_gap_median"] = round(float(np.median(ad)), 2)
                for nm, mask in (("gap_lt25", ad < 25), ("gap_lt50", ad < 50), ("gap_gt100", ad > 100)):
                    v, lo, hi = pct(int(mask.sum()), n)
                    r[f"{nm}_pct"], r[f"{nm}_lo_pct"], r[f"{nm}_hi_pct"] = v, lo, hi
                r["team_spread_median"] = round(float(np.median(inner)), 1)
                # Win rate of the higher-rated side: matches where both team averages are exactly equal are left out
                d = g["rating_gap"].to_numpy()
                w = g["axis_win"].to_numpy()
                nz = d != 0
                fav_win = np.where(d[nz] > 0, w[nz], 1 - w[nz])
                nf = int(nz.sum())
                v, lo, hi = pct(int(fav_win.sum()), nf)
                r["n_matches_with_higher_side"] = nf
                r["higher_side_win_rate_pct"], r["higher_side_win_lo_pct"], r["higher_side_win_hi_pct"] = v, lo, hi
                r["flag"] = "undetermined_small_n" if n < MIN_N else ""
                rows.append(r)
    # one row per day
    for day, g in t.groupby("date"):
        spread, ad, inner = metrics(g)
        pn = next((nm for nm, a, b in PERIODS if a[:10] <= day < b[:10]), "")
        day_rows.append({"table": "by_day", "mode": mode, "period": pn, "date_utc": day,
                         "weekday": pd.Timestamp(day).day_of_week + 1,
                         "n_matches": len(g), "n_matches_incl_filtered": raw_by_day.get(day, ""),
                         "max_minus_min_median": round(float(np.median(spread)), 1),
                         "max_minus_min_p90": round(float(np.percentile(spread, 90)), 1),
                         "abs_gap_median": round(float(np.median(ad)), 2),
                         "gap_lt25_pct": round(100 * float((ad < 25).mean()), 2),
                         "gap_lt50_pct": round(100 * float((ad < 50).mean()), 2),
                         "gap_gt100_pct": round(100 * float((ad > 100).mean()), 2),
                         "team_spread_median": round(float(np.median(inner)), 1)})
    # one row per 4 hours (the "date_utc" column holds the start of the 4-hour block)
    t["block"] = (t["start_utc"].str[:11]
                  + (t["start_utc"].str[11:13].astype(int) // 4 * 4).astype(str).str.zfill(2) + ":00")
    for blk, g in t.groupby("block"):
        spread, ad, inner = metrics(g)
        day = blk[:10]
        pn = next((nm for nm, a, b in PERIODS if a[:10] <= day < b[:10]), "")
        day_rows.append({"table": "by_4h", "mode": mode, "period": pn, "date_utc": blk,
                         "n_matches": len(g),
                         "max_minus_min_median": round(float(np.median(spread)), 1),
                         "max_minus_min_p90": round(float(np.percentile(spread, 90)), 1),
                         "abs_gap_median": round(float(np.median(ad)), 2),
                         "gap_lt25_pct": round(100 * float((ad < 25).mean()), 2),
                         "gap_lt50_pct": round(100 * float((ad < 50).mean()), 2),
                         "gap_gt100_pct": round(100 * float((ad > 100).mean()), 2),
                         "team_spread_median": round(float(np.median(inner)), 1),
                         "flag": "undetermined_small_n" if len(g) < MIN_N else ""})

cols = ["table", "mode", "period", "band", "date_utc", "weekday", "n_days", "n_matches", "matches_per_day",
        "matches_per_day_incl_filtered", "n_matches_incl_filtered",
        "max_minus_min_median", "max_minus_min_p90", "abs_gap_median",
        "gap_lt25_pct", "gap_lt25_lo_pct", "gap_lt25_hi_pct",
        "gap_lt50_pct", "gap_lt50_lo_pct", "gap_lt50_hi_pct",
        "gap_gt100_pct", "gap_gt100_lo_pct", "gap_gt100_hi_pct",
        "team_spread_median", "n_matches_with_higher_side", "higher_side_win_rate_pct", "higher_side_win_lo_pct",
        "higher_side_win_hi_pct", "flag"]
out = pd.DataFrame(rows + day_rows)
for c in cols:
    if c not in out:
        out[c] = ""
out = out[cols]
for c in ("weekday", "n_matches_with_higher_side"):
    out[c] = out[c].astype("Int64")
out.to_csv(os.path.join(P.out_dir("before_after"), "before_after.csv"), index=False, encoding="utf-8-sig")
print("wrote before_after.csv,", len(out), "rows")
