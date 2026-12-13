# -*- coding: utf-8 -*-
"""Queue simulation: replay real 4v4 automatch traffic through the matchmaker and report wait times and match quality.

How the simulation works
- Input: a match table (one row per real match, see simulation/README.md, "Input format").
- Every player-match becomes one queue entry. Enqueue time = the real match start time - ASSUMED_WAIT_S (0 by
  default), so all reported waits are "extra waiting compared with the current system".
- Parties are inferred: two players who were on the same team in 2+ matches on the same UTC day are linked, and the
  linked groups within a team are its parties. A party's region is that of its highest-rated member.
- Each UTC day is simulated separately: the queue is searched every TICK_S seconds until 20 minutes past midnight;
  players who enqueue in the last 20 minutes of the day are excluded from the statistics.
- Players leave the queue when matched and do not re-queue. "Carried last match" is tracked within a day, in the
  order the simulated matches were formed.

Usage (from the repository root):
  python simulation/simulate.py --matches simulation/sample_data/sample_matches.csv.gz --out output/sample
  python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset default \
         --variants base,party0,opt50,half_s1,half_s2,no_wide_rule
  python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset strict --variants base

All random draws use fixed seeds derived from the day and the variant, so a rerun gives the same tables.

Outputs (in --out): overview.csv, players.csv, relax.csv, party.csv, high_tier_wait.csv, plus runs/ (per variant and
day intermediate results; can be deleted).
"""
import argparse
import csv
import gzip
import math
import os
import pickle
import sys
import time
from multiprocessing import Pool

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "matchmaking"))   # the matchmaker package
from matchmaker import PRESETS, with_changes             # noqa: E402
from matchmaker.core import Unit, is_wide_party, carried_flags   # noqa: E402
from matchmaker.queue import Matchmaker                  # noqa: E402

TAIL = 20 * 60
PAIRS = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
SOURCE = "# Data source: coh3stats.com open data (or the input file given to simulate.py)"

# Variants: name -> (parameter changes, region lock, share of whole matches removed, seed)
VARIANTS = {
    "base":         ({}, False, 0.0, 0),
    "party0":       ({"PARTY_MIRROR_MIN": 0.0}, False, 0.0, 0),          # parties do not wait for same-structure opponents
    "opt50":        ({"OPT_IN_RATE": 0.5}, False, 0.0, 0),               # half of the units accept relaxation
    "half_s1":      ({}, False, 0.5, 1),                                 # half the population (whole matches removed), seed 1
    "half_s2":      ({}, False, 0.5, 2),                                 # same, seed 2
    "no_wide_rule": ({"PARTY_SPREAD_LIMIT": 10 ** 9}, False, 0.0, 0),    # no wide parties (no boost, no halving)
    "region":       ({}, True, 0.0, 0),                                  # only match within the same region (see simulation/README.md: not usable)
}

# Expected-win model for wide parties, fitted on coh3stats.com open data (patch 3.0, strict party detection):
# logit P(wide side wins) = a + b0 * side + b1 * (true average gap, wide side - opponent) / 100, side = +1 Allies / -1 Axis.
WIDE_WIN_MODEL = dict(a=0.1761, b0=-0.1209, b1=0.8915)

BANDS = ["<1200", "1200-1399", "1400-1599", "1600-1799", "1800+"]


# ------------------------------------------------------------------ input
def prepare(path):
    """Read the match table, infer parties, and build per-day unit lists."""
    rows = []
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        r = csv.reader(line for line in f if not line.startswith("#"))
        head = next(r)
        col = {h: i for i, h in enumerate(head)}
        for x in r:
            rows.append(x)
    n = len(rows)
    pid = np.empty((n, 2, 4), np.int64)
    old = np.empty((n, 2, 4), np.int64)
    region = np.zeros((n, 2, 4), np.int64)
    has_region = "a1_region" in col
    for m, x in enumerate(rows):
        for s, pre in ((0, "a"), (1, "x")):
            slot = []
            for i in range(4):
                slot.append((int(float(x[col[f"{pre}{i+1}_oldrating"]])), int(x[col[f"{pre}{i+1}_profile_id"]]),
                             int(x[col[f"{pre}{i+1}_region"]]) if has_region else 0))
            slot.sort(key=lambda v: (-v[0], v[1]))                       # rank 1-4: rating high to low, ties by id
            for i, (rt, q, rg) in enumerate(slot):
                old[m, s, i], pid[m, s, i], region[m, s, i] = rt, q, rg
    start = np.array([int(float(x[col["startgametime"]])) for x in rows], np.int64)
    mid = np.array([int(x[col["match_id"]]) for x in rows]) if "match_id" in col else np.arange(n)
    o = np.lexsort((mid, start))
    pid, old, region, start = pid[o], old[o], region[o], start[o]
    day = start // 86400
    # parties: the same pair of players on the same team in 2+ matches on the same UTC day
    cnt = {}
    for m in range(n):
        for s in (0, 1):
            for i, j in PAIRS:
                k = (min(pid[m, s, i], pid[m, s, j]), max(pid[m, s, i], pid[m, s, j]), day[m])
                cnt[k] = cnt.get(k, 0) + 1
    gid = np.tile(np.arange(4), (n, 2, 1))
    for m in range(n):
        for s in (0, 1):
            parent = [0, 1, 2, 3]

            def find(x):
                while parent[x] != x:
                    x = parent[x]
                return x
            any_b = False
            for i, j in PAIRS:
                k = (min(pid[m, s, i], pid[m, s, j]), max(pid[m, s, i], pid[m, s, j]), day[m])
                if cnt[k] >= 2:
                    any_b = True
                    a, b = find(i), find(j)
                    parent[max(a, b)] = min(a, b)
            if any_b:
                for x in range(4):
                    gid[m, s, x] = find(x)
    days = {}
    for d in np.unique(day):
        idx = np.nonzero(day == d)[0]
        U = []   # (arrival, side, ratings, pids, region, match index)
        for m in idx:
            for s in (0, 1):
                for g in np.unique(gid[m, s]):
                    slots = np.nonzero(gid[m, s] == g)[0]      # already sorted high to low
                    U.append((int(start[m]), s, tuple(int(v) for v in old[m, s, slots]),
                              tuple(int(v) for v in pid[m, s, slots]), int(region[m, s, slots[0]]), int(m)))
        days[int(d)] = dict(units=U, act_old=old[idx], act_pid=pid[idx], act_start=start[idx], act_gid=gid[idx])
    return days


# ------------------------------------------------------------------ one (variant, day)
_DAYS = None


def _init(days_path):
    global _DAYS
    with open(days_path, "rb") as f:
        _DAYS = pickle.load(f)


def run_job(job):
    name, preset, variant, d, run_dir = job
    changes, region_lock, dropm, seed = VARIANTS[variant]
    p = with_changes(PRESETS[preset], **changes)
    D = _DAYS[d]
    units = D["units"]
    n = len(units)
    rng = np.random.default_rng([d, 77])
    opted = rng.random(n) < p.OPT_IN_RATE                        # accepts relaxation when asked (one draw per unit; the leader decides)
    active = np.ones(n, bool)
    if dropm > 0:
        r2 = np.random.default_rng([d, 7000 + seed])
        gone = r2.random(max(u[5] for u in units) + 1) < dropm   # remove whole matches (all 8 players), keeping both sides equal
        active = ~gone[[u[5] for u in units]]
    mm = Matchmaker(p, seed=d * 10 + seed, region_lock=region_lock)
    day0 = d * 86400
    t_end = day0 + 86400 + TAIL
    order = sorted(range(n), key=lambda i: (units[i][0], i))
    nxt = 0
    t = day0
    res_t = np.full(n, -1, np.int64)       # match start time
    res_m = np.full(n, -1, np.int64)       # simulated match index
    res_cap = np.zeros(n, np.int64)
    waited_ticks = np.zeros(n, np.int64)
    short_ticks = np.zeros(n, np.int64)    # checks at which one side had fewer than 4 players in the unit's matchable pool
    player_rows = {}
    matches = []
    wide_sides = []
    tic = time.time()
    while t <= t_end:
        while nxt < n and units[order[nxt]][0] - p.ASSUMED_WAIT_S <= t:
            i = order[nxt]
            nxt += 1
            if not active[i]:
                continue
            a, s, rs, ps, rg, _m = units[i]
            mm.add(Unit(uid=i, side=s, ratings=rs, pids=ps, enqueue_t=a - p.ASSUMED_WAIT_S,
                        opted_in=bool(opted[i]), region=rg))
        for m in mm.tick(t):
            mi = len(matches)
            for k, (team, pids) in enumerate(((m.allies, m.allies_pids), (m.axis, m.axis_pids))):
                for u in team:
                    res_t[u.uid] = t
                    res_m[u.uid] = mi
                    res_cap[u.uid] = m.unit_cap[u.uid]
                    team_wide = bool((m.allies_wide if k == 0 else m.axis_wide).any())
                    for j in range(u.size):
                        rank = pids.index(u.pids[j])
                        # (|own true position gap|, carried, |own matchmaking position gap|, non-member teammate of a wide party)
                        player_rows[(u.uid, j)] = (abs(int(m.d_true[rank])), m.carried[u.pids[j]], abs(int(m.d[rank])),
                                                   team_wide and not is_wide_party(u.ratings, p))
            comp_a = sorted(u.size for u in m.allies)
            comp_x = sorted(u.size for u in m.axis)
            true_gap = float(m.allies_true.mean() - m.axis_true.mean())
            matches.append((t, *[int(x) for x in m.d_true], true_gap,
                            int(max(comp_a) > 1), int(max(comp_x) > 1), int(comp_a == comp_x), int(m.wide),
                            int(np.abs(m.d).max())))
            for sign, wmask in ((1, m.allies_wide), (-1, m.axis_wide)):
                if wmask.any():                      # side with a wide party: side, true average gap (own - opponent), wide members
                    wide_sides.append((sign, sign * true_gap, int(wmask.sum())))
        if mm.units:                                 # side-shortage bookkeeping
            cnt = {}
            for u in mm.units.values():
                key = (u.region if region_lock else 0, u.side)
                cnt[key] = cnt.get(key, 0) + u.size
            for u in mm.units.values():
                g = u.region if region_lock else 0
                waited_ticks[u.uid] += 1
                if cnt.get((g, 1 - u.side), 0) < 4 or cnt.get((g, u.side), 0) < 4:
                    short_ticks[u.uid] += 1
        t += p.TICK_S
    secs = time.time() - tic
    P = {k: [] for k in ("pid", "rating", "unit", "usize", "uwide", "arr", "opted", "wait", "mt", "match",
                         "absdiff", "carried", "cap", "short_frac", "region", "side", "absdiff_mm", "wide_mate")}
    for i in range(n):
        if not active[i]:
            continue
        a, s, rs, ps, rg, _m = units[i]
        wide = is_wide_party(rs, p)
        for j in range(len(rs)):
            P["pid"].append(ps[j]); P["rating"].append(rs[j]); P["unit"].append(i); P["usize"].append(len(rs))
            P["uwide"].append(wide); P["arr"].append(a); P["opted"].append(bool(opted[i]))
            P["wait"].append(res_t[i] - a if res_t[i] >= 0 else -1); P["mt"].append(res_t[i]); P["match"].append(res_m[i])
            ad, c, adm, wm = player_rows.get((i, j), (-1, False, -1, False))
            P["absdiff"].append(ad); P["carried"].append(c); P["cap"].append(res_cap[i])
            P["absdiff_mm"].append(adm); P["wide_mate"].append(wm)
            P["short_frac"].append(short_ticks[i] / waited_ticks[i] if waited_ticks[i] else 0.0)
            P["region"].append(rg); P["side"].append(s)
    P = {k: np.asarray(v) for k, v in P.items()}
    # one row per match: start, d1-d4 (true ratings, Allies - Axis), true average gap, Allies has a party, Axis has a party,
    # same structure, has a wide party, max matchmaking position gap
    M = np.array(matches, dtype=float).reshape(-1, 11)
    out = dict(name=name, day=d, secs=secs, P=P, M=M, W=np.array(wide_sides, dtype=float).reshape(-1, 3), pos_cap=p.POS_CAP,
               ask_at_min=p.ASK_AT_MIN, spread_limit=p.PARTY_SPREAD_LIMIT)
    with open(os.path.join(run_dir, f"{name}_{d}.pkl"), "wb") as f:
        pickle.dump(out, f)
    return name, d, secs, len(matches)


# ------------------------------------------------------------------ statistics
def band_of(x):
    return np.array(BANDS, dtype=object)[np.searchsorted([1200, 1400, 1600, 1800], np.asarray(x, float), side="right")]


def wilson(k, n, z=1.959964):
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def r4(x):
    return "" if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 4)


def pr(prefix, k, n):
    p, lo, hi = wilson(int(k), int(n))
    return {f"{prefix}_rate": r4(p), f"{prefix}_lo": r4(lo), f"{prefix}_hi": r4(hi)}


def write(out_dir, name, desc, rows):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(os.path.join(out_dir, name), "w", encoding="utf-8", newline="") as f:
        f.write(SOURCE + "\n# " + desc + "\n")
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)
    print("wrote", name, len(rows), "rows")


def load_run(run_dir, name, dl):
    Ps, Ms, Ws = [], [], []
    off = 0
    meta = None
    for d in dl:
        with open(os.path.join(run_dir, f"{name}_{d}.pkl"), "rb") as f:
            r = pickle.load(f)
        meta = r
        P, M = dict(r["P"]), r["M"]
        P["day"] = np.full(len(P["pid"]), d)
        P["gmatch"] = np.where(P["match"] >= 0, P["match"] + off, -1)
        off += len(M)
        Ps.append(P)
        Ms.append(M)
        Ws.append(r["W"])
    P = {k: np.concatenate([x[k] for x in Ps]) for k in Ps[0]}
    return P, np.concatenate(Ms), np.concatenate(Ws), meta


def actual(days, dl, pos_cap=150, spread_limit=500):
    """The real matches in the same per-entry / per-match layout as the simulation (no waits)."""
    P = {k: [] for k in ("pid", "rating", "absdiff", "carried", "t", "gmatch", "usize", "uwide", "day")}
    M = []
    for d in dl:
        D = days[d]
        old, pid, gid, st = D["act_old"], D["act_pid"], D["act_gid"], D["act_start"]
        for m in range(len(old)):
            dd = old[m, 0] - old[m, 1]
            ca, cb = carried_flags(dd)
            gm = len(M)
            comps = []
            for s, cf in ((0, ca), (1, cb)):
                bc = np.bincount(gid[m, s], minlength=4)
                comps.append(sorted(bc[bc > 0].tolist()))
                for k in range(4):
                    mem = old[m, s][gid[m, s] == gid[m, s, k]]
                    P["pid"].append(pid[m, s, k]); P["rating"].append(old[m, s, k]); P["absdiff"].append(abs(int(dd[k])))
                    P["carried"].append(bool(cf[k])); P["t"].append(st[m]); P["gmatch"].append(gm)
                    P["usize"].append(len(mem))
                    P["uwide"].append(len(mem) > 1 and int(mem.max() - mem.min()) > spread_limit)
                    P["day"].append(d)
            M.append((st[m], *dd.tolist(), old[m, 0].mean() - old[m, 1].mean(),
                      int(max(comps[0]) > 1), int(max(comps[1]) > 1), int(comps[0] == comps[1]), 0))
    P = {k: np.asarray(v) for k, v in P.items()}
    P["wide_mate"] = np.zeros(len(P["pid"]), bool)
    M = np.array(M, float).reshape(-1, 10)
    return P, np.column_stack([M, np.abs(M[:, 1:5]).max(1) if len(M) else np.zeros(0)])


def sequence_stats(pid, order_key, flag_arr, rating):
    """Per player in time order: matches, share flagged, any two in a row, more than 3 in any 10 consecutive,
    median rating, number of back-to-back pairs."""
    o = np.lexsort((order_key, pid))
    p, f, r = pid[o], flag_arr[o].astype(int), rating[o]
    out = []
    if len(p) == 0:
        return np.zeros((0, 6))
    starts = np.r_[0, np.nonzero(p[1:] != p[:-1])[0] + 1, len(p)]
    for a, b in zip(starts[:-1], starts[1:]):
        x = f[a:b]
        n = len(x)
        pairs = int((x[1:] & x[:-1]).sum()) if n > 1 else 0
        win = bool((np.convolve(x, np.ones(10, int), "valid") > 3).any()) if n >= 10 else False
        out.append((n, x.mean(), pairs > 0, win, np.median(r[a:b]), pairs))
    return np.array(out, dtype=float).reshape(-1, 6)


def med(x):
    return r4(np.median(x)) if len(x) else ""


def report(days, run_dir, out_dir, names):
    dl = sorted(days)
    overview, relax, party, persons, high = [], [], [], [], []
    wm_ = WIDE_WIN_MODEL
    for name in ["actual"] + names:
        W = np.zeros((0, 3))
        if name == "actual":
            P, M = actual(days, dl)
            ok = np.ones(len(P["pid"]), bool)
            matched = ok
            order_key = P["t"].astype(np.int64) * 1_000_000 + P["gmatch"]
            pos_cap, ask_min = 150, 5.0
        else:
            P, M, W, meta = load_run(run_dir, name, dl)
            ok = P["arr"] < (P["day"] + 1) * 86400 - TAIL               # entries in the last 20 minutes of a day are excluded
            matched = P["match"] >= 0
            order_key = P["mt"].astype(np.int64) * 1_000_000 + P["gmatch"]
            pos_cap, ask_min = meta["pos_cap"], meta["ask_at_min"]
        maxpos = np.abs(M[:, 1:5]).max(1) if len(M) else np.zeros(0)
        avgg = np.abs(M[:, 5]) if len(M) else np.zeros(0)
        gi = np.maximum(P["gmatch"], 0)
        pmax = np.where(P["gmatch"] >= 0, maxpos[gi] if len(M) else np.nan, np.nan)
        pavg = np.where(P["gmatch"] >= 0, avgg[gi] if len(M) else np.nan, np.nan)
        band = band_of(P["rating"])
        for b in ["ALL"] + BANDS:
            sel = ok if b == "ALL" else ok & (band == b)
            row = {"version": name, "player_band": b, "n_player_entries": int(sel.sum())}
            if b == "ALL":          # match quality: ALL row counts matches
                n = len(M)
                row.update(quality_unit="matches", n_matches=n)
                for th in (150, 200, 300):
                    row.update(pr(f"all_pos_le{th}", (maxpos <= th).sum(), n))
                row["max_pos_gap_median"] = med(maxpos)
                row["avg_gap_median"] = med(avgg)
                row.update(pr("all_pos_le150_matchmaking_ratings", (M[:, 10] <= 150).sum() if n else 0, n))
            else:                   # band rows count the player entries of that band, by the match they played in
                s2 = sel & matched
                n = int(s2.sum())
                row.update(quality_unit="player_entries", n_matches="")
                for th in (150, 200, 300):
                    row.update(pr(f"all_pos_le{th}", (pmax[s2] <= th).sum(), n))
                row["max_pos_gap_median"] = med(pmax[s2])
                row["avg_gap_median"] = med(pavg[s2])
            if name != "actual":    # waiting
                w = np.where(matched, P["wait"], np.inf).astype(float)[sel]
                n = len(w)
                short = P["short_frac"][sel] >= 0.5
                row["wait_median_s"] = med(w)
                for mnt in (5, 10, 20):
                    row.update(pr(f"wait_over_{mnt}min", (w > mnt * 60).sum(), n))
                um = np.isinf(w)
                row.update(pr("unmatched", um.sum(), n))
                row.update(pr("unmatched_side_shortage", (um & short).sum(), n))
                row.update(pr("unmatched_by_rule", (um & ~short).sum(), n))
                row.update(pr("entries_mostly_side_shortage", short.sum(), n))
                w2 = w[~short]
                row["wait_median_s_excl_shortage"] = med(w2)
                row.update(pr("wait_over_10min_excl_shortage", (w2 > 600).sum(), len(w2)))
            s2 = sel & matched      # carried
            row.update(pr("carried", P["carried"][s2].sum(), s2.sum()))
            if name != "actual":
                # not relaxed (cap still POS_CAP) but placed at an own position over POS_CAP (matchmaking ratings)
                fo = s2 & (P["cap"] <= pos_cap) & (P["absdiff_mm"] > pos_cap)
                row.update(pr("forced_over150_not_relaxed", fo.sum(), s2.sum()))
                row["forced_over150_gap_median"] = med(P["absdiff_mm"][fo])
                row.update(pr("carried_other_types", (P["carried"][s2] & ~fo[s2]).sum(), s2.sum()))
            row["flag"] = "undetermined_small_n" if row["n_player_entries"] < 100 else ""
            overview.append(row)
        # ---- frequent players
        m2 = ok & matched
        sc = sequence_stats(P["pid"][m2], order_key[m2], P["carried"][m2], P["rating"][m2])
        sb = sequence_stats(P["pid"][m2], order_key[m2], P["absdiff"][m2] > 150, P["rating"][m2])
        o = np.lexsort((order_key[matched], P["pid"][matched]))
        pp, cc, dd_ = P["pid"][matched][o], P["carried"][matched][o].astype(bool), P["day"][matched][o]
        nxt = (pp[1:] == pp[:-1]) & cc[1:] & cc[:-1]
        same_day_pairs = int((nxt & (dd_[1:] == dd_[:-1])).sum())
        cross_day_pairs = int((nxt & (dd_[1:] != dd_[:-1])).sum())
        freq = sc[:, 0] >= 10
        fb = band_of(sc[:, 4])
        for b in ["ALL"] + BANDS:
            s = freq if b == "ALL" else freq & (fb == b)
            n = int(s.sum())
            row = {"version": name, "player_band_median_rating": b, "n_players_10plus": n}
            row.update(pr("carried_gt3_in_any_10", sc[s, 3].sum(), n))
            row.update(pr("own_pos_gt150_over_30pct", (sb[s, 1] > 0.30).sum(), n))
            row.update(pr("own_pos_gt150_two_in_a_row", sb[s, 2].sum(), n))
            if b == "ALL":
                row["carried_back_to_back_same_day"] = same_day_pairs
                row["carried_back_to_back_across_days"] = cross_day_pairs
            row["flag"] = "undetermined_small_n" if n < 100 else ""
            persons.append(row)
        if name == "actual":
            pvs = M[:, 6] != M[:, 7]
            row = {"version": name, "n_matches": len(M)}
            row.update(pr("party_vs_all_solo_matches", pvs.sum(), len(M)))
            row.update(pr("same_structure_party_matches", ((M[:, 6] + M[:, 7] > 0) & (M[:, 8] == 1)).sum(), len(M)))
            for k in (1, 2, 3, 4):
                row[f"n_entries_size{k}"] = int((ok & (P["usize"] == k)).sum())
            row.update(pr("wide_party_entries_share", (ok & P["uwide"].astype(bool)).sum(), ok.sum()))
            party.append(row)
            continue
        # ---- relaxation
        s = ok & matched & P["opted"] & (P["wait"] >= ask_min * 60)
        cap = P["cap"][s]
        n = int(s.sum())
        for lo, hi, nm in ((200, 200, "200"), (250, 250, "250"), (300, 300, "300"), (350, 450, "350-450"), (500, 10 ** 9, "500+")):
            inb = (cap >= lo) & (cap <= hi)
            row = {"version": name, "cap_at_match": nm, "n_opted_matched_after_ask": n}
            row.update(pr("share", inb.sum(), n))
            row.update(pr("own_pos_gt150_in_tier", (P["absdiff"][s][inb] > 150).sum(), inb.sum()))
            relax.append(row)
        nopt = ok & matched & ~P["opted"] & (P["wait"] >= ask_min * 60)
        row = {"version": name, "cap_at_match": "not_opted (150)", "n_opted_matched_after_ask": int(nopt.sum())}
        row.update(pr("own_pos_gt150_in_tier", (P["absdiff"][nopt] > 150).sum(), nopt.sum()))
        relax.append(row)
        # ---- parties
        pvs = M[:, 6] != M[:, 7]
        row = {"version": name, "n_matches": len(M)}
        row.update(pr("party_vs_all_solo_matches", pvs.sum(), len(M)))
        row.update(pr("same_structure_party_matches", ((M[:, 6] + M[:, 7] > 0) & (M[:, 8] == 1)).sum(), len(M)))
        row.update(pr("matches_with_wide_party", M[:, 9].sum(), len(M)))
        for k in (1, 2, 3, 4):
            s = ok & (P["usize"] == k)
            row[f"n_entries_size{k}"] = int(s.sum())
            w = np.where(matched, P["wait"], np.inf).astype(float)[s]
            row[f"wait_median_s_size{k}"] = med(w)
            row.update(pr(f"wait_over_10min_size{k}", (w > 600).sum(), len(w)))
        s = ok & P["uwide"].astype(bool)
        row.update(pr("wide_party_entries_share", s.sum(), ok.sum()))
        w = np.where(matched, P["wait"], np.inf).astype(float)[s]
        row["wide_wait_median_s"] = med(w)
        row.update(pr("wide_wait_over_10min", (w > 600).sum(), len(w)))
        row.update(pr("wide_unmatched", np.isinf(w).sum(), len(w)))
        s2 = ok & ~P["uwide"].astype(bool)
        w = np.where(matched, P["wait"], np.inf).astype(float)[s2]
        row["others_wait_median_s"] = med(w)
        row.update(pr("others_wait_over_5min", (w > 300).sum(), len(w)))
        row.update(pr("others_wait_over_10min", (w > 600).sum(), len(w)))
        row.update(pr("others_unmatched", np.isinf(w).sum(), len(w)))
        wm = ok & matched & P["wide_mate"].astype(bool)
        row["wide_teammate_entries"] = int(wm.sum())
        row.update(pr("wide_teammate_entries_share", wm.sum(), (ok & matched).sum()))
        row.update(pr("wide_teammate_carried", P["carried"][wm].sum(), wm.sum()))
        if len(W):
            pw = 1 / (1 + np.exp(-(wm_["a"] + wm_["b0"] * W[:, 0] + wm_["b1"] * W[:, 1] / 100)))
            row["wide_sides"] = len(W)
            row["wide_true_avg_gap_mean"] = r4(W[:, 1].mean())
            row["wide_expected_win_regression"] = r4(pw.mean())
            for k in (2, 3, 4):
                sk = W[:, 2] == k
                row[f"wide_expected_win_members{k}"] = r4(pw[sk].mean()) if sk.any() else ""
        party.append(row)
        # ---- high tier
        w_all = np.where(matched, P["wait"], np.inf).astype(float)
        r = P["rating"]
        for g, gm in (("ALL", np.ones(len(r), bool)), ("1800+", r >= 1800), ("1600-1799", (r >= 1600) & (r < 1800)), ("<1600", r < 1600)):
            sel = ok & gm
            n = int(sel.sum())
            x = w_all[sel]
            row = {"version": name, "player_band": g, "n_player_entries": n}
            row.update(pr("within_5min", (x <= 300).sum(), n))
            row.update(pr("5_to_10min", ((x > 300) & (x <= 600)).sum(), n))
            row.update(pr("over_10min_incl_unmatched", (x > 600).sum(), n))
            row.update(pr("within_10min", (x <= 600).sum(), n))
            row.update(pr("unmatched", np.isinf(x).sum(), n))
            row["wait_median_s"] = med(x)
            s2 = sel & matched
            if g == "ALL":
                row["n_matches"] = len(M)
                row.update(pr("match_all_pos_le150_true", (maxpos <= 150).sum(), len(M)))
                row["match_max_pos_gap_median_true"] = med(maxpos)
                row["carried_back_to_back_same_day"] = same_day_pairs
            else:
                row.update(pr("match_all_pos_le150_true", (pmax[s2] <= 150).sum(), s2.sum()))
                row["match_max_pos_gap_median_true"] = med(pmax[s2])
            row.update(pr("carried", P["carried"][s2].sum(), s2.sum()))
            if g == "1800+":
                row["target_met"] = bool(n and (x <= 300).mean() >= 0.5 and (x <= 600).mean() >= 0.8 and (x > 600).mean() < 0.2)
            high.append(row)
        print("report:", name, flush=True)
    os.makedirs(out_dir, exist_ok=True)
    write(out_dir, "overview.csv",
          "Per version and rating band: match quality (true ratings; ALL row per match, band rows per player entry of that band; "
          "all_pos_le150_matchmaking_ratings uses matchmaking ratings, i.e. wide-party members boosted), waiting (extra waiting "
          "compared with the current system), unmatched (split into side shortage and rule), carried entries.", overview)
    write(out_dir, "players.csv",
          "Frequent players (10+ matches): more than 3 carried in any 10 consecutive matches, own position gap over 150 in more than "
          "30% of matches, ever two in a row; back-to-back carried pairs (must be 0 within a day; days are simulated separately).", persons)
    write(out_dir, "relax.csv", "Entries that opted in and were matched after being asked, by the cap at match time; and the share whose own "
          "position gap exceeded 150 in each tier.", relax)
    write(out_dir, "party.csv", "Parties: party-vs-all-solo matches, waits by unit size, wide-party share / waits / unmatched, other players' "
          "waits, wide-party non-member teammates carried, and wide parties' expected win rate from the open-data regression "
          "(logit = a + b0 * side + b1 * true average gap / 100).", party)
    write(out_dir, "high_tier_wait.csv",
          "Waits by group (ALL, 1800+, 1600-1799, <1600): within 5 min / 5-10 min / over 10 min including unmatched / unmatched "
          "(Wilson 95% intervals), true-rating quality of their matches, carried entries; target_met = 1800+ reaches "
          "within 5 min >= 50%, within 10 min >= 80%, over 10 min < 20%.", high)


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser(description="Replay 4v4 automatch traffic through the reference matchmaker.")
    ap.add_argument("--matches", required=True, help="match table (.csv or .csv.gz), see simulation/README.md, 'Input format'")
    ap.add_argument("--preset", default="default", choices=sorted(PRESETS))
    ap.add_argument("--variants", default="base", help="comma-separated: " + ", ".join(VARIANTS))
    ap.add_argument("--out", default=None, help="output folder (default: output/simulation/<preset>)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    out_dir = a.out or os.path.join("output", "simulation", a.preset)
    run_dir = os.path.join(out_dir, "runs")
    os.makedirs(run_dir, exist_ok=True)
    days_path = os.path.join(out_dir, "days.pkl")
    tic = time.time()
    days = prepare(a.matches)
    with open(days_path, "wb") as f:
        pickle.dump(days, f)
    print(f"{sum(len(v['act_old']) for v in days.values())} matches over {len(days)} day(s), read in {time.time() - tic:.0f}s")
    variants = [v.strip() for v in a.variants.split(",") if v.strip()]
    for v in variants:
        if v not in VARIANTS:
            raise SystemExit(f"unknown variant {v!r}; choose from {', '.join(VARIANTS)}")
    names = [a.preset if v == "base" else f"{a.preset}_{v}" for v in variants]
    jobs = [(nm, a.preset, v, d, run_dir) for nm, v in zip(names, variants) for d in sorted(days)
            if not os.path.exists(os.path.join(run_dir, f"{nm}_{d}.pkl"))]
    jobs.sort(key=lambda j: -len(days[j[3]]["units"]))
    if jobs:
        with Pool(min(a.workers, len(jobs)), initializer=_init, initargs=(days_path,)) as pool:
            for i, r in enumerate(pool.imap_unordered(run_job, jobs, chunksize=1)):
                print(f"{i+1}/{len(jobs)} {r[0]} day {r[1]}: {r[3]} matches in {r[2]:.0f}s", flush=True)
    report(days, run_dir, out_dir, names)
    print(f"done in {time.time() - tic:.0f}s; results in {out_dir}")


if __name__ == "__main__":
    main()
