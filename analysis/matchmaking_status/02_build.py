# -*- coding: utf-8 -*-
"""Step 2: filter the 4v4 automatch matches, arrange them into per-match arrays (one row per match), infer
parties, and write the daily filter counts (daily_counts.csv) and the compact match table
(data/tables/matches_compact.csv.gz, the simulator input).
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/matchmaking_status/02_build.py
"""
import csv
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C

df = pd.read_csv(os.path.join(C.WORK, "players_4v4.csv.gz"))
fs = pd.read_csv(os.path.join(C.WORK, "file_stats.csv"))

# ---------- filtering ----------
df["side"] = np.where(df.race_id.isin(C.ALLIES), 0, np.where(df.race_id.isin(C.AXIS), 1, -1))
g = df.groupby("match_id", sort=False)
m = pd.DataFrame({
    "file_day": g.file_day.first(),
    "n_rep": g.size(),
    "has_rating": g.oldrating.apply(lambda s: s.notna().all()),
})
tm = df.groupby(["match_id", "teamid"], sort=False).agg(
    n=("side", "size"), smin=("side", "min"), smax=("side", "max"),
    rmin=("resulttype", "min"), rmax=("resulttype", "max"))
tmg = tm.groupby("match_id", sort=False)
m["two_teams_of_4"] = (tmg.size() == 2) & (tmg.n.min() == 4) & (tmg.n.max() == 4)
m["pure_sides"] = (tmg.apply(lambda x: bool((x.smin == x.smax).all() and (x.smin >= 0).all()
                                            and x.smin.nunique() == 2)))
m["clear_result"] = tmg.apply(lambda x: bool((x.rmin == x.rmax).all() and x.rmin.nunique() == 2))
m["zero_rating"] = g.oldrating.apply(lambda s: bool((s == 0).any()))

step1 = m.n_rep == 8
step2 = step1 & m.two_teams_of_4
step3 = step2 & m.has_rating
step4 = step3 & m.pure_sides
keep = step4 & m.clear_result
m["keep"] = keep

rows = []
for r in fs.itertuples(index=False):
    if r.status != "ok":
        rows.append({"date_utc": r.file_day, "file_status": "missing"})
        continue
    x = m[m.file_day == r.file_day]
    rows.append({
        "date_utc": r.file_day, "file_status": "ok",
        "n_matches_all_modes": int(r.n_matches_all_modes),
        "n_matchtype23": int(r.n_matchtype23),
        "n_8_players": int(step1[x.index].sum()),
        "n_two_teams_of_4": int(step2[x.index].sum()),
        "n_all_have_oldrating": int(step3[x.index].sum()),
        "n_removed_mixed_sides": int((step3 & ~m.pure_sides)[x.index].sum()),
        "n_removed_unclear_result": int((step4 & ~m.clear_result)[x.index].sum()),
        "n_kept": int(keep[x.index].sum()),
        "n_kept_with_a_zero_rating_player": int((keep & m.zero_rating)[x.index].sum()),
    })
C.write_table("daily_counts.csv",
              "Matches per day: all modes in the raw file, matchtype_id=23 (4v4 automatch), and the number of "
              "matches left after each filtering step.", rows)

# ---------- arrange into arrays ----------
k = df[df.match_id.isin(m.index[keep])].copy()
k["games"] = k.wins + k.losses            # includes this match (wins and losses are post-match counts)
k = k.sort_values(["startgametime", "match_id", "side", "oldrating", "profile_id"],
                  ascending=[True, True, True, False, True], kind="stable")
N = len(k) // 8
assert len(k) == N * 8


def arr(col, dtype=None):
    a = k[col].to_numpy()
    if dtype:
        a = a.astype(dtype)
    return a.reshape(N, 2, 4)


pid = arr("profile_id", np.int64)
old = arr("oldrating", np.int64)
new = arr("newrating", np.int64)
race = arr("race_id", np.int64)
games = arr("games", np.int64)
region = arr("region", np.int64)
country = arr("country", "U2")
streak = arr("streak", np.int64)
res = arr("resulttype", np.int64)
side = arr("side", np.int64)
assert (side[:, 0, :] == 0).all() and (side[:, 1, :] == 1).all()
assert (np.diff(old, axis=2) <= 0).all()
match_id = arr("match_id", np.int64)[:, 0, 0]
start = arr("startgametime", np.int64)[:, 0, 0]
end = arr("completiontime", np.int64)[:, 0, 0]
mapname = k["mapname"].to_numpy().astype(str).reshape(N, 8)[:, 0]
allies_win = res[:, 0, 0] == 1
assert (res[:, 0, :] == res[:, 0, :1]).all() and (res[:, 1, :] == 1 - res[:, 0, :1]).all()
assert len(np.unique(match_id)) == N
print("matches kept", N, flush=True)

# ---------- party inference ----------
# The data has no party marker (matchhistorymember.statgroup_id always equals the player's own personal_statgroup_id).
# Approximation: when the same pair of players is on the same team in 2 or more matches within 3 hours (by match
# start time), the pair is treated as linked in those matches;
# the groups that the links connect within one team are the parties.
WINDOW = 3 * 3600
PAIRS = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]


def chain_size(a_ids, b_ids, t):
    """a_ids, b_ids: arrays of player ids of the same length (one pair per element); t: match start time.
    The encounters of the same pair are sorted by time, and two consecutive encounters no more than 3 hours apart
    are linked into one chain; returns, for each encounter, the length of the chain it belongs to"""
    lo = np.minimum(a_ids, b_ids)
    hi = np.maximum(a_ids, b_ids)
    key = lo * np.int64(1 << 31) + hi
    o = np.lexsort((t, key))
    ks, ts_ = key[o], t[o]
    newc = np.ones(len(o), bool)
    newc[1:] = ~((ks[1:] == ks[:-1]) & (ts_[1:] - ts_[:-1] <= WINDOW))
    cid = np.cumsum(newc) - 1
    out = np.zeros(len(o), np.int64)
    out[o] = np.bincount(cid)[cid]
    return out


pa, pb, pt = [], [], []
for s in (0, 1):
    for i, j in PAIRS:
        pa.append(pid[:, s, i]); pb.append(pid[:, s, j]); pt.append(start)
team_chain = chain_size(np.concatenate(pa), np.concatenate(pb), np.concatenate(pt)).reshape(2, 6, N)


def parties(bf):
    """bf[side, pair, match]: whether the pair is linked -> (party number within the team, size of the player's party)"""
    gid_arr = np.zeros((N, 2, 4), np.int64)    # 0 = solo; 1, 2 = which party within the team
    size_arr = np.ones((N, 2, 4), np.int64)    # size of the player's party; 1 for solo
    for s in (0, 1):
        for n in np.nonzero(bf[s].any(axis=0))[0]:
            parent = [0, 1, 2, 3]

            def find(x):
                while parent[x] != x:
                    x = parent[x]
                return x
            for p, (i, j) in enumerate(PAIRS):
                if bf[s, p, n]:
                    parent[find(i)] = find(j)
            roots = [find(x) for x in range(4)]
            gid = 0
            for rt in sorted(set(roots)):
                mem = [x for x in range(4) if roots[x] == rt]
                if len(mem) >= 2:
                    gid += 1
                    for x in mem:
                        gid_arr[n, s, x] = gid
                        size_arr[n, s, x] = len(mem)
    return gid_arr, size_arr


# Two party definitions: loose = the original definition, "2 or more matches on the same team within 3 hours";
# strict = 3 or more matches in a row on the same team (fewer false positives, but misses parties that played only 2 matches)
party_gid, party_size = parties(team_chain >= 2)
party_gid_strict, party_size_strict = parties(team_chain >= 3)

# Control: pairs of opponents (on different teams) who are opponents again within 3 hours, as a reference for
# "the matchmaker happened to put them together again"
oa, ob, ot = [], [], []
for i in range(4):
    for j in range(4):
        oa.append(pid[:, 0, i]); ob.append(pid[:, 1, j]); ot.append(start)
opp_chain = chain_size(np.concatenate(oa), np.concatenate(ob), np.concatenate(ot)).reshape(16, N)
print("teammate pairs: 2 or more matches", round(float((team_chain >= 2).mean()), 4), " 3 or more matches", round(float((team_chain >= 3).mean()), 4))
print("opponent pairs: 2 or more matches", round(float((opp_chain >= 2).mean()), 4), " 3 or more matches", round(float((opp_chain >= 3).mean()), 4), flush=True)

np.savez_compressed(
    os.path.join(C.WORK, "matches.npz"),
    match_id=match_id, start=start, end=end, mapname=mapname, allies_win=allies_win,
    pid=pid, old=old, new=new, race=race, games=games, region=region, country=country,
    streak=streak, party_gid=party_gid, party_size=party_size,
    party_gid_strict=party_gid_strict, party_size_strict=party_size_strict,
    team_chain=team_chain.astype(np.int16), opp_chain=opp_chain.astype(np.int16))

# ---------- compact table: from 5 November on, one row per match ----------
sel = np.nonzero(start >= C.D_1105)[0]
C.P.ensure(C.P.TABLES)
path = C.P.MATCHES_COMPACT                    # contains player ids; kept under data/, not committed
import gzip
head = ["match_id", "start_utc", "startgametime", "duration_s", "map", "winner"]
for s, pre in ((0, "a"), (1, "x")):
    for i in range(4):
        head += [f"{pre}{i+1}_{c}" for c in
                 ("profile_id", "side", "faction", "oldrating", "newrating", "games", "country", "region")]
with gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=6) as f:
    f.write(C.SOURCE_LINE + "\n")
    f.write("# One row per match. a1-a4 are Allies and x1-x4 are Axis, each sorted by pre-match rating from high to low; "
            "games = wins + losses (including this match); region is leaderboardregion_id; times are UTC.\n")
    w = csv.writer(f)
    w.writerow(head)
    st_iso = pd.to_datetime(start[sel], unit="s").strftime("%Y-%m-%dT%H:%M:%SZ")
    for q, n in enumerate(sel):
        row = [match_id[n], st_iso[q], start[n], end[n] - start[n], mapname[n],
               "allies" if allies_win[n] else "axis"]
        for s, sname in ((0, "allies"), (1, "axis")):
            for i in range(4):
                row += [pid[n, s, i], sname, C.RACE[int(race[n, s, i])], old[n, s, i], new[n, s, i],
                        games[n, s, i], country[n, s, i], region[n, s, i]]
        w.writerow(row)
print("wrote matches_compact.csv.gz:", len(sel), "matches,", round(os.path.getsize(path) / 1e6, 1), "MB")
