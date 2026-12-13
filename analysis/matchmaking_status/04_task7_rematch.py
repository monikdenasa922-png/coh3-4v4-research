# -*- coding: utf-8 -*-
"""Step 4: task 7, re-matching experiment: swap players between real matches that started in the same time
bucket (sides fixed, parties moved whole) by local search, and see how much match quality could improve.
Method: bucket the matches by start time (2, 5, 10 minutes) and swap players only between matches in the same
bucket; sides are not changed (Allies swap only with Allies); parties are swapped whole, and only with a unit of
the same size; local search starts from the actual assignment and accepts only swaps that lower the total cost,
until a full pass brings no improvement.
Local search does not guarantee the optimum, so the result is "at least this much improvement is possible". The
data has no queue-entry time; the match start time is used as an approximation.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/matchmaking_status/04_task7_rematch.py
"""
import os
import sys
import time

import numba as nb
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from common import pr, flag, med, r1, r4

OBJ_AVG, OBJ_RULE = 0, 1


@nb.njit
def sort4_desc(v):
    for i in range(1, 4):
        x = v[i]
        j = i - 1
        while j >= 0 and v[j] < x:
            v[j + 1] = v[j]
            j -= 1
        v[j + 1] = x


@nb.njit
def match_cost(allies, axis, obj):
    """Cost of one match. obj=0: difference between the two teams' average ratings (times 4, to keep it an integer);
    obj=1: sum of the absolute position gaps + absolute value of the signed sum of the four position gaps
    + 1000 for each position whose gap exceeds 150"""
    if obj == 0:
        return abs(allies.sum() - axis.sum())
    a = allies.copy()
    x = axis.copy()
    sort4_desc(a)
    sort4_desc(x)
    s = 0
    tot = 0
    pen = 0
    for k in range(4):
        d = a[k] - x[k]
        s += abs(d)
        tot += d
        if abs(d) > 150:
            pen += 1000
    return s + abs(tot) + pen


@nb.njit
def local_search(R, G, SIG, PX, obj):
    """R[M,2,4] ratings, G unit ids (members of the same party share one id), SIG swap signatures (only units with
    the same signature can be swapped), PX player indices.
    Modifies the arrays in place; returns (number of passes, number of swaps)"""
    M = R.shape[0]
    cost = np.empty(M, np.int64)
    for m in range(M):
        cost[m] = match_cost(R[m, 0], R[m, 1], obj)
    ta = np.empty(4, np.int64)
    tb = np.empty(4, np.int64)
    sa = np.empty(4, np.int64)
    sb = np.empty(4, np.int64)
    passes = 0
    swaps = 0
    improved = True
    while improved:
        improved = False
        passes += 1
        for s in range(2):
            for a in range(M - 1):
                for b in range(a + 1, M):
                    for i in range(4):
                        gi = G[a, s, i]
                        rep = True
                        for ii in range(i):
                            if G[a, s, ii] == gi:
                                rep = False
                        if not rep:
                            continue
                        for j in range(4):
                            gi = G[a, s, i]          # after the previous swap this slot may hold a different player
                            gj = G[b, s, j]
                            rep = True
                            for jj in range(j):
                                if G[b, s, jj] == gj:
                                    rep = False
                            if not rep:
                                continue
                            if SIG[a, s, i] != SIG[b, s, j]:
                                continue
                            na = 0
                            nb_ = 0
                            for k in range(4):
                                if G[a, s, k] == gi:
                                    sa[na] = k
                                    na += 1
                                if G[b, s, k] == gj:
                                    sb[nb_] = k
                                    nb_ += 1
                            if na != nb_:
                                continue
                            for k in range(4):
                                ta[k] = R[a, s, k]
                                tb[k] = R[b, s, k]
                            for t in range(na):
                                ta[sa[t]] = R[b, s, sb[t]]
                                tb[sb[t]] = R[a, s, sa[t]]
                            if s == 0:
                                ca = match_cost(ta, R[a, 1], obj)
                                cb = match_cost(tb, R[b, 1], obj)
                            else:
                                ca = match_cost(R[a, 0], ta, obj)
                                cb = match_cost(R[b, 0], tb, obj)
                            if ca + cb < cost[a] + cost[b]:
                                for t in range(na):
                                    ka = sa[t]
                                    kb = sb[t]
                                    R[a, s, ka], R[b, s, kb] = R[b, s, kb], R[a, s, ka]
                                    G[a, s, ka], G[b, s, kb] = G[b, s, kb], G[a, s, ka]
                                    SIG[a, s, ka], SIG[b, s, kb] = SIG[b, s, kb], SIG[a, s, ka]
                                    PX[a, s, ka], PX[b, s, kb] = PX[b, s, kb], PX[a, s, ka]
                                cost[a] = ca
                                cost[b] = cb
                                swaps += 1
                                improved = True
    return passes, swaps


def unit_arrays(party_gid, region, split, by_region):
    """Build the unit ids G and the swap signatures SIG. With split=True every player is a unit of their own (the
    upper-bound version without the party constraint).
    With by_region=True only units from the same region can be swapped (for parties, the members' combination of
    regions must be the same)"""
    n = party_gid.shape[0]
    base = (np.arange(n * 8).reshape(n, 2, 4)).astype(np.int64)
    G = base.copy()
    SIG = np.ones((n, 2, 4), np.int64)
    if not split:
        for s in (0, 1):
            for g in (1, 2):
                mk = party_gid[:, s, :] == g                       # [n,4]
                rows = np.nonzero(mk.any(1))[0]
                for r in rows:
                    slots = np.nonzero(mk[r])[0]
                    G[r, s, slots] = base[r, s, slots[0]]
                    SIG[r, s, slots] = len(slots)
    if by_region:
        sig2 = np.zeros_like(SIG)
        table = {}
        for r in range(n):
            for s in (0, 1):
                for g in np.unique(G[r, s]):
                    slots = np.nonzero(G[r, s] == g)[0]
                    key = tuple(sorted(int(v) for v in region[r, s, slots]))
                    sig2[r, s, slots] = table.setdefault(key, len(table) + 1)
        SIG = sig2
    return G, SIG


def simulate(old, start, party_gid, region, width, obj, split, by_region):
    n = old.shape[0]
    R = old.copy()
    G, SIG = unit_arrays(party_gid, region, split, by_region)
    G0 = G.copy()
    PX = np.arange(n * 8).reshape(n, 2, 4).astype(np.int64)
    bucket = start // width
    edges = np.r_[0, np.nonzero(np.diff(bucket))[0] + 1, n]        # start is already sorted by time
    sizes = np.diff(edges)
    tot_swaps = 0
    for a, b in zip(edges[:-1], edges[1:]):
        if b - a >= 2:
            _, sw = local_search(R[a:b], G[a:b], SIG[a:b], PX[a:b], obj)
            tot_swaps += sw
    # Self-check: no player was added or lost; each bucket and each side still holds the same players; no party was split
    assert np.array_equal(np.sort(PX.ravel()), np.arange(n * 8))
    home = PX // 8                                                 # which match the player in each slot originally came from
    assert (bucket[home] == bucket[:, None, None]).all()
    assert (((PX % 8) // 4) == np.array([0, 1])[None, :, None]).all()
    for s in (0, 1):
        g = np.sort(G[:, s, :], axis=1)
        g0 = np.sort(G0[:, s, :], axis=1)
        # the unit-size composition of each team is unchanged (parties move in and out whole)
        cnt = lambda z: np.sort((z[:, :, None] == z[:, None, :]).sum(2), axis=1)
        assert np.array_equal(cnt(g), cnt(g0))
    moved = (home != np.arange(n)[:, None, None]).mean()
    Rs = -np.sort(-R, axis=2)
    return Rs, moved, tot_swaps, sizes


def summary_metrics(old_sorted, mask):
    m = C.derive(old_sorted[mask])
    n = int(mask.sum())
    row = {"n_matches": n}
    if n == 0:
        return row
    row.update(pr("acceptable150", m.acc150.sum(), n))
    row.update(pr("acceptable100", m.acc100.sum(), n))
    row["max_pos_gap_median"] = med(m.max_pos)
    row["avg_gap_median"] = med(m.avg_gap)
    row.update(pr("avg_gap_ge100", (m.avg_gap >= 100).sum(), n))
    return row


def main():
    D = C.load()
    sel = D.start >= C.D_1113
    old, start = D.old[sel], D.start[sel]
    region, hour = D.region[sel], D.hour[sel]
    parties = {"keep_parties_loose": D.party_gid[sel], "keep_parties_strict": D.party_gid_strict[sel],
               "no_party_limit_upper_bound": None}
    last = C.date_of(D.data_end - 1)[5:].replace("-", "")
    scopes = {"1117_only": start >= C.D_1117, "1113-%s" % last: np.ones(len(start), bool)}
    objectives = [("avg_only", OBJ_AVG, False), ("new_rule", OBJ_RULE, False),
                  ("new_rule_same_region", OBJ_RULE, True)]

    configs = [("actual", "n/a", "n/a", old, 0.0, 0, None)]
    t0 = time.time()
    for width in (2, 5, 10):
        for oname, obj, by_region in objectives:
            for pname, pg in parties.items():
                split = pg is None
                Rs, moved, swaps, sizes = simulate(old, start, D.party_gid[sel] if split else pg, region,
                                                   width * 60, obj, split, by_region)
                configs.append((oname, width, pname, Rs, moved, swaps, sizes))
                print(f"bucket width {width} min / {oname} / {pname}: {swaps} swaps, player entries moved to another match {moved:.1%}, "
                      f"acceptable(150) {C.derive(Rs).acc150.mean():.1%}  elapsed so far {time.time()-t0:.0f}s", flush=True)

    rows = []
    for sname, sm in scopes.items():
        for oname, width, pname, Rs, moved, swaps, sizes in configs:
            keys = {"scope": sname, "objective": oname, "bucket_minutes": width, "party_handling": pname}
            row = {"table": "overall", **keys, **summary_metrics(Rs, sm)}
            if oname != "actual":
                mv = (Rs[sm] != old[sm]).any(axis=(1, 2))
                row.update(pr("matches_changed", mv.sum(), int(sm.sum())))
                if sname != "1117_only":
                    row["moved_player_share"] = r4(moved)
                    row["n_swaps"] = swaps
                    row["matches_per_bucket_median"] = med(np.repeat(sizes, sizes))
                    row["matches_in_single_match_bucket_share"] = r4((sizes == 1).sum() / sizes.sum())
            rows.append(row)
    for sname, sm in scopes.items():
        for oname, width, pname, Rs, moved, swaps, sizes in configs:
            keys = {"scope": sname, "objective": oname, "bucket_minutes": width, "party_handling": pname}
            for h in range(24):
                r = summary_metrics(Rs, sm & (hour == h))
                r["flag"] = flag(r["n_matches"])
                rows.append({"table": "by_hour", **keys, "hour_utc": h, **r})
    for sname, sm in scopes.items():
        for oname, width, pname, Rs, moved, swaps, sizes in configs:
            keys = {"scope": sname, "objective": oname, "bucket_minutes": width, "party_handling": pname}
            own = Rs[sm]
            within = np.abs(own - own[:, ::-1, :]) <= 150          # the player's opponent in the same position is within 150 points
            band = C.band_of(own.ravel())
            w = within.ravel()
            for b in ["ALL"] + C.BAND_NAMES:
                bm = np.ones(len(w), bool) if b == "ALL" else (band == b)
                n = int(bm.sum())
                rows.append({"table": "by_player_band", **keys, "player_band": b, "n_player_slots": n,
                             **pr("opponent_within150", w[bm].sum(), n), "flag": flag(n)})
    C.write_table(
        "task7_rematch_simulation.csv",
        "Re-matching experiment. objective: actual = the actual matches; avg_only = looks at the average rating only; "
        "new_rule = sum of the absolute position gaps + absolute value of their signed sum + 1000 for each position whose gap exceeds 150; "
        "new_rule_same_region = the same, but only players with the same leaderboardregion_id may be swapped. "
        "bucket_minutes is the bucket width of the match start time. "
        "party_handling: keep_parties_loose = parties are not split (the original definition, i.e. the loose party definition); "
        "keep_parties_strict = uses the strict party definition; "
        "no_party_limit_upper_bound = no party constraint (upper bound). "
        "Local search does not guarantee the optimum, so the result is \"at least this much improvement is possible\"; "
        "queue-entry time is approximated by the match start time. "
        "by_player_band groups by the rating band of the player's own pre-match rating and gives the share of player entries "
        "whose opponent in the same position is within 150 points.", rows)


if __name__ == "__main__":
    main()
