# -*- coding: utf-8 -*-
"""Build the one-row-per-match tables (4v4 and 3v3) from the per-day player tables.
Only these matches are kept: automatch, complete teams, one side all Axis and the other all Allies,
every player has a pre-match rating, and the result is unambiguous.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/open_data/03_build_tables.py
Reads data/daily/, writes data/tables/match_table_4v4.csv.gz and match_table_3v3.csv.gz (they contain
player ids and are not committed), plus output/data_checks/filter_stats_by_day.csv and filter_stats_by_version.csv.
Note: this match table treats a pre-match rating of 0 as "no rating", so matches with such a player are
left out (0.39% of 4v4). It turned out later that 0 is the rating floor, not a missing value; the scripts
in matchmaking_status/ and recompute/ keep those matches.
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

from common import AXIS, ALLIES, RACE, WEHR, band_of, version_of

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

MID = P.DAILY
CHECKS = P.out_dir("data_checks")

NUM = ["oldrating", "newrating", "wins", "losses", "teamid", "race_id", "resulttype",
       "startgametime", "completiontime"]


def read_day(path):
    return pd.read_csv(path, keep_default_na=False, na_values={c: [""] for c in NUM},
                       dtype={"mapname": str, "country": str})


def build(df, mt, k, stats):
    """df: one day's player table; mt: matchtype_id; k: players per team. Returns the wide match table (DataFrame)"""
    d = df[df["matchtype_id"] == mt]
    n_all = d["match_id"].nunique()
    stats["n_all_matches_of_mode"] = stats.get("n_all_matches_of_mode", 0) + n_all
    if n_all == 0:
        return None
    cnt = d.groupby("match_id")["slot"].transform("size")
    ok_n = (cnt == 2 * k) & (d["n_reports"] == 2 * k)
    stats["removed_incomplete_teams"] = stats.get("removed_incomplete_teams", 0) + d.loc[~ok_n, "match_id"].nunique()
    d = d[ok_n].copy()
    if len(d) == 0:
        return None
    race = d["race_id"].to_numpy(dtype=float)
    side = np.where(np.isin(race, AXIS), 0, np.where(np.isin(race, ALLIES), 1, 2))
    d["side"] = side
    d = d.sort_values(["match_id", "side", "slot"], kind="stable")
    n = len(d) // (2 * k)

    def arr(col, dtype=float):
        return d[col].to_numpy(dtype=dtype).reshape(n, 2 * k)

    side2 = arr("side", int)
    team = arr("teamid")
    old = arr("oldrating")
    new = arr("newrating")
    res = arr("resulttype")
    race2 = arr("race_id")
    wins = arr("wins")
    losses = arr("losses")
    pid = d["profile_id"].to_numpy(dtype=np.int64).reshape(n, 2 * k)
    ctry = d["country"].to_numpy(dtype=object).reshape(n, 2 * k)
    mid = d["match_id"].to_numpy(dtype=np.int64).reshape(n, 2 * k)[:, 0]
    start = d["startgametime"].to_numpy(dtype=float).reshape(n, 2 * k)[:, 0]
    comp = d["completiontime"].to_numpy(dtype=float).reshape(n, 2 * k)[:, 0]
    mapn = d["mapname"].to_numpy(dtype=object).reshape(n, 2 * k)[:, 0]

    ok_side = (side2[:, :k] == 0).all(1) & (side2[:, k:] == 1).all(1)
    ok_team = ((team[:, :k] == team[:, :1]).all(1) & (team[:, k:] == team[:, k:k + 1]).all(1)
               & (team[:, 0] != team[:, k]))
    ok_comp = ok_side & ok_team
    ok_rate = np.all(np.nan_to_num(old, nan=0.0) > 0, axis=1)
    r_ax, r_al = res[:, 0], res[:, k]
    ok_res = ((res[:, :k] == r_ax[:, None]).all(1) & (res[:, k:] == r_al[:, None]).all(1)
              & np.isin(r_ax, (0, 1)) & np.isin(r_al, (0, 1)) & (r_ax + r_al == 1))
    stats["removed_not_axis_vs_allies"] = stats.get("removed_not_axis_vs_allies", 0) + int((~ok_comp).sum())
    stats["removed_no_prematch_rating"] = stats.get("removed_no_prematch_rating", 0) + int((ok_comp & ~ok_rate).sum())
    stats["removed_unclear_result"] = stats.get("removed_unclear_result", 0) + int((ok_comp & ok_rate & ~ok_res).sum())
    keep = ok_comp & ok_rate & ok_res
    stats["kept"] = stats.get("kept", 0) + int(keep.sum())
    if keep.sum() == 0:
        return None

    out = {
        "match_id": mid[keep],
        "start_utc": pd.to_datetime(start[keep], unit="s").strftime("%Y-%m-%d %H:%M:%S"),
        "startgametime": start[keep].astype(np.int64),
        "duration_s": (comp[keep] - start[keep]).astype(np.int64),
        "map": mapn[keep],
        "patch": version_of(start[keep]),
    }
    race_name = np.vectorize(lambda x: RACE.get(int(x), "unknown"), otypes=[object])
    for j in range(2 * k):
        pre = f"axis{j + 1}" if j < k else f"allies{j - k + 1}"
        out[f"{pre}_profile_id"] = pid[keep, j]
        out[f"{pre}_faction"] = race_name(race2[keep, j])
        out[f"{pre}_oldrating"] = old[keep, j].astype(np.int64)
        nw = new[keep, j]
        out[f"{pre}_newrating"] = pd.array(np.where(np.isnan(nw), -1, nw).astype(np.int64)).astype("Int64")
        out[f"{pre}_country"] = ctry[keep, j]
        # wins and losses are the counts after this match was settled, so the number of games before the
        # match is their sum minus 1 (see DATA_SOURCES.md for the evidence)
        tot = wins[keep, j] + losses[keep, j] - 1
        out[f"{pre}_games_before"] = pd.array(np.where(np.isnan(tot), -1, tot).astype(np.int64)).astype("Int64")
    o = old[keep]
    ax_mean, al_mean = o[:, :k].mean(1), o[:, k:].mean(1)
    out["axis_avg_rating"] = np.round(ax_mean, 2)
    out["allies_avg_rating"] = np.round(al_mean, 2)
    out["rating_gap"] = np.round(ax_mean - al_mean, 2)
    out["match_max_rating"] = o.max(1).astype(np.int64)
    out["match_min_rating"] = o.min(1).astype(np.int64)
    out["axis_team_spread"] = (o[:, :k].max(1) - o[:, :k].min(1)).astype(np.int64)
    out["allies_team_spread"] = (o[:, k:].max(1) - o[:, k:].min(1)).astype(np.int64)
    out["n_wehrmacht"] = (race2[keep, :k] == WEHR).sum(1)
    out["axis_win"] = (r_ax[keep] == 1).astype(int)
    allm = o.mean(1)
    out["avg_rating_all"] = np.round(allm, 2)
    out["band"] = band_of(allm)
    return pd.DataFrame(out)


def main():
    files = sorted(glob.glob(os.path.join(MID, "players-*.csv.gz")))
    print(len(files), "days in total")
    conf = {"4v4": (23, 4), "3v3": (22, 3)}
    parts = {m: [] for m in conf}
    stats_rows = []
    for i, path in enumerate(files):
        tsday = int(re.search(r"players-(\d+)\.csv\.gz$", path).group(1))
        df = read_day(path)
        for mode, (mt, k) in conf.items():
            st = {}
            w = build(df, mt, k, st)
            if w is not None:
                parts[mode].append(w)
            st.update({"mode": mode, "date_utc": pd.to_datetime(tsday, unit="s").strftime("%Y-%m-%d"),
                       "patch": version_of(np.array([tsday]))[0]})
            stats_rows.append(st)
        if (i + 1) % 20 == 0:
            print("  processed", i + 1, "days", flush=True)
    st = pd.DataFrame(stats_rows).fillna(0)
    cols = ["mode", "date_utc", "patch", "n_all_matches_of_mode", "removed_incomplete_teams",
            "removed_not_axis_vs_allies", "removed_no_prematch_rating", "removed_unclear_result", "kept"]
    for c in cols:
        if c not in st:
            st[c] = 0
    st = st[cols]
    for c in cols[3:]:
        st[c] = st[c].astype(int)
    st.to_csv(os.path.join(CHECKS, "filter_stats_by_day.csv"), index=False, encoding="utf-8-sig")
    summ = st.groupby(["mode", "patch"], sort=False)[cols[3:]].sum().reset_index()
    summ.insert(2, "n_days", st.groupby(["mode", "patch"], sort=False)["date_utc"].nunique().values)
    summ.to_csv(os.path.join(CHECKS, "filter_stats_by_version.csv"), index=False, encoding="utf-8-sig")
    print(summ.to_string(index=False))
    for mode in conf:
        t = pd.concat(parts[mode], ignore_index=True)
        dup = int(t["match_id"].duplicated().sum())
        t = t.drop_duplicates("match_id").sort_values("startgametime", kind="stable")
        P.ensure(P.TABLES)
        out = P.MATCH_TABLE.format(mode=mode)
        t.to_csv(out, index=False, encoding="utf-8-sig", compression={"method": "gzip", "compresslevel": 6})
        print(mode, "match table:", len(t), "matches,", dup, "duplicate match_id ->", os.path.relpath(out, P.REPO))


if __name__ == "__main__":
    main()
