# -*- coding: utf-8 -*-
"""Recompute five earlier analyses on the full coh3stats open data (position gaps, the top slot, parties,
party rating spread, the November 2026 adjustments), for patch 3.0 and patch 2.2.5.
The five analyses were first computed on a small sample from cohdb.com, which is not part of this repository.
Data source: coh3stats.com open data

Scope: 4v4 automatch (matchtype_id = 23), computed once for the period after 3.0 went live (2026-11-05 to 11-17)
and once for 2.2.5 (2026-01-29 to 03-31).
Input: data/daily/players-<day timestamp>.csv.gz (produced by analysis/open_data/02_extract.py; read only).
The filters are the same as in analysis/matchmaking_status/02_build.py: 8 players, two teams of 4, every player
has a pre-match rating, one team all Axis and the other all Allies, a clear result.
Pre-match ratings of 0 are kept (0 is the rating floor, not a missing value).
Rating bands are by the average rating of the 8 players in the match: <1000, 1000-1199, 1200-1399, 1400-1599,
1600-1799, 1800+.
Pre-match predicted win rate: not available in the open data; estimated with the Elo formula on the two teams'
average ratings: 1 / (1 + 10^(-average rating gap/400)).
Parties: the data has no party marker; the approximation of task 4 in analysis/matchmaking_status is reused:
  loose party definition = the same pair of players on the same team in 2 or more matches within 3 hours;
  strict party definition = 3 or more in a row. Both are reported.

Usage (from the repository root):  python analysis/recompute/recompute.py
Output: output/recompute/recompute_*.csv
"""
import csv
import datetime as dt
import gzip
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

OUT = os.path.join(P.OUT, "recompute")
DAYDIR = P.DAILY
SOURCE = "# Data source: coh3stats.com open data"
AXIS = (137123, 198437)
ALLIES = (129494, 203852)
UTC = dt.timezone.utc


def ts(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp())


VERSIONS = {"v3.0": (ts(2026, 11, 5), ts(2026, 11, 18)), "v2.2.5": (ts(2026, 1, 29), ts(2026, 4, 1))}
BAND_EDGES = [1000, 1200, 1400, 1600, 1800]
BAND_NAMES = ["<1000", "1000-1199", "1200-1399", "1400-1599", "1600-1799", "1800+"]
PAIRS = [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]


# ------------------------------------------------------------------ statistics helpers
def wilson(k, n, z=1.959964):
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def r4(x):
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def pr(prefix, k, n):
    p, lo, hi = wilson(int(k), int(n))
    return {f"{prefix}_k": int(k), f"{prefix}_n": int(n), f"{prefix}_rate": r4(p), f"{prefix}_lo": r4(lo), f"{prefix}_hi": r4(hi)}


def med(a):
    return r4(np.median(a)) if len(a) else ""


def flag(n, small=100):
    return "undetermined_small_n" if n < small else ""


def band_of(x):
    return np.array(BAND_NAMES, dtype=object)[np.searchsorted(BAND_EDGES, np.asarray(x, float), side="right")]


def logit_fit(X, y, iters=60):
    """Logistic regression (Newton's method in numpy). X contains the intercept column. Returns (coefficients, standard errors)."""
    beta = np.zeros(X.shape[1])
    for _ in range(iters):
        p = 1 / (1 + np.exp(-(X @ beta)))
        w = p * (1 - p)
        step = np.linalg.solve(X.T @ (X * w[:, None]), X.T @ (y - p))
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    p = 1 / (1 + np.exp(-(X @ beta)))
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ (X * (p * (1 - p))[:, None]))))
    return beta, se


def write(name, desc, rows):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), "w", encoding="utf-8-sig", newline="") as f:
        f.write(SOURCE + "\n# " + desc + "\n")
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)
    print("wrote", name, len(rows), "rows", flush=True)


# ------------------------------------------------------------------ load the data
def load(version):
    a, b = VERSIONS[version]
    recs = {}
    for day in range(a, b, 86400):
        path = os.path.join(DAYDIR, f"players-{day}.csv.gz")
        if not os.path.exists(path):
            print("missing file", os.path.basename(path))
            continue
        with gzip.open(path, "rt", encoding="utf-8") as f:
            r = csv.reader(f)
            h = {c: i for i, c in enumerate(next(r))}
            for x in r:
                if x[h["matchtype_id"]] != "23":
                    continue
                recs.setdefault(int(x[h["match_id"]]), []).append(
                    (int(x[h["startgametime"]]), int(x[h["profile_id"]]), int(x[h["teamid"]]), int(x[h["race_id"]]),
                     x[h["resulttype"]], x[h["oldrating"]]))
    old, pid, win, start = [], [], [], []
    n_all = len(recs)
    for mid, ps in recs.items():
        if len(ps) != 8 or any(p[5] == "" for p in ps):
            continue
        teams = {}
        for p in ps:
            teams.setdefault(p[2], []).append(p)
        if len(teams) != 2 or any(len(t) != 4 for t in teams.values()):
            continue
        sides = {}
        ok = True
        for t in teams.values():
            s = {0 if p[3] in ALLIES else (1 if p[3] in AXIS else -1) for p in t}
            res = {p[4] for p in t}
            if len(s) != 1 or -1 in s or len(res) != 1 or res.pop() not in ("0", "1"):
                ok = False
                break
            sides[s.pop()] = t
        if not ok or len(sides) != 2 or sides[0][0][4] == sides[1][0][4]:
            continue
        o2, p2 = [], []
        for s in (0, 1):
            t = sorted(sides[s], key=lambda p: (-int(float(p[5])), p[1]))
            o2.append([int(float(p[5])) for p in t])
            p2.append([p[1] for p in t])
        old.append(o2); pid.append(p2); win.append(sides[0][0][4] == "1"); start.append(ps[0][0])
    o = np.argsort(np.array(start), kind="stable")
    D = dict(old=np.array(old, np.int64)[o], pid=np.array(pid, np.int64)[o],
             allies_win=np.array(win)[o], start=np.array(start, np.int64)[o])
    print(version, "4v4 automatch:", n_all, "matches, kept in the table:", len(o), "matches", flush=True)
    D["party"], D["party_strict"] = parties(D["pid"], D["start"])
    return D


def chain_size(a_ids, b_ids, t, window=3 * 3600):
    lo = np.minimum(a_ids, b_ids)
    hi = np.maximum(a_ids, b_ids)
    key = lo * np.int64(1 << 31) + hi
    o = np.lexsort((t, key))
    ks, ts_ = key[o], t[o]
    newc = np.ones(len(o), bool)
    newc[1:] = ~((ks[1:] == ks[:-1]) & (ts_[1:] - ts_[:-1] <= window))
    cid = np.cumsum(newc) - 1
    out = np.zeros(len(o), np.int64)
    out[o] = np.bincount(cid)[cid]
    return out


def parties(pid, start):
    """Returns gid[N,2,4] for both party definitions: party number within the team (0 = solo; 1, 2 = which party)"""
    N = len(start)
    pa, pb, pt = [], [], []
    for s in (0, 1):
        for i, j in PAIRS:
            pa.append(pid[:, s, i]); pb.append(pid[:, s, j]); pt.append(start)
    chain = chain_size(np.concatenate(pa), np.concatenate(pb), np.concatenate(pt)).reshape(2, 6, N)
    outs = []
    for need in (2, 3):
        bf = chain >= need
        gid = np.zeros((N, 2, 4), np.int64)
        for s in (0, 1):
            for n in np.nonzero(bf[s].any(axis=0))[0]:
                parent = [0, 1, 2, 3]

                def find(x):
                    while parent[x] != x:
                        x = parent[x]
                    return x
                for p_, (i, j) in enumerate(PAIRS):
                    if bf[s, p_, n]:
                        parent[find(i)] = find(j)
                roots = [find(x) for x in range(4)]
                g = 0
                for rt in sorted(set(roots)):
                    mem = [x for x in range(4) if roots[x] == rt]
                    if len(mem) >= 2:
                        g += 1
                        for x in mem:
                            gid[n, s, x] = g
        outs.append(gid)
    return outs


def derive(D):
    old = D["old"]
    d = old[:, 0, :] - old[:, 1, :]                 # Allies - Axis, by rank
    D["d"] = d
    D["maxpos"] = np.abs(d).max(1)
    D["avgdiff"] = old[:, 0, :].mean(1) - old[:, 1, :].mean(1)
    D["avg8"] = old.reshape(len(old), 8).mean(1)
    D["band"] = band_of(D["avg8"])
    flat = old.reshape(len(old), 8)
    D["hi"], D["lo"] = flat.max(1), flat.min(1)
    D["elo_allies"] = 1 / (1 + 10 ** (-D["avgdiff"] / 400))


# ------------------------------------------------------------------ 1. current state of the position gaps
def item1(Ds):
    rows = []
    for v, D in Ds.items():
        for b in ["ALL"] + BAND_NAMES:
            m = np.ones(len(D["d"]), bool) if b == "ALL" else D["band"] == b
            n = int(m.sum())
            row = {"version": v, "band_avg8": b, "n_matches": n,
                   "avg_gap_median": med(np.abs(D["avgdiff"][m])), "max_pos_gap_median": med(D["maxpos"][m])}
            row.update(pr("all_pos_le100", (D["maxpos"][m] <= 100).sum(), n))
            row.update(pr("all_pos_le150", (D["maxpos"][m] <= 150).sum(), n))
            c = m & (np.abs(D["avgdiff"]) <= 25)
            row.update(pr("avg_le25_some_pos_ge100", (D["maxpos"][c] >= 100).sum(), c.sum()))
            row["flag"] = flag(n)
            rows.append(row)
    write("recompute_1_position_gaps.csv",
          "Current state of the position gaps: for each rating band (by the average rating of the 8 players in the match), "
          "the number of matches, the median average rating gap between the two teams, the median largest position gap, "
          "and the share of matches with all four position gaps within 100 / 150; "
          "plus, among matches with an average rating gap within 25, the share with at least one position gap of 100 or more.", rows)
    return rows


# ------------------------------------------------------------------ 2. top slot (rank 1)
def item2(Ds):
    rows, reg = [], []
    for v, D in Ds.items():
        d = D["d"]
        close = np.abs(d.sum(1)) <= 100                # the two teams' total ratings differ by at most 100
        top = d[:, 0]
        top_side_wins = np.where(top > 0, D["allies_win"], ~D["allies_win"])
        others_opp = np.where(top > 0, (d[:, 1:] < 0).all(1), (d[:, 1:] > 0).all(1))
        for th in (150, 200, 300):
            for sub, extra in (("all", np.ones(len(d), bool)), ("others_all_opp_higher", others_opp)):
                m = close & (np.abs(top) >= th) & extra
                n = int(m.sum())
                row = {"version": v, "filter": "team_total_gap_le100", "top_gap_ge": th, "subset": sub, "n_matches": n}
                row.update(pr("top_higher_side_wins", top_side_wins[m].sum(), n))
                row["elo_pred_top_side_mean"] = r4(np.where(top > 0, D["elo_allies"], 1 - D["elo_allies"])[m].mean()) if n else ""
                row["flag"] = flag(n)
                rows.append(row)
        y = D["allies_win"].astype(float)
        X1 = np.column_stack([np.ones(len(d)), d / 100.0])
        b1, s1 = logit_fit(X1, y)
        for nm, bb, ss in zip(["intercept", "d1", "d2", "d3", "d4"], b1, s1):
            reg.append({"version": v, "model": "A: win ~ d1+d2+d3+d4 (per 100)", "term": nm, "coef": r4(bb), "se": r4(ss), "n": len(d)})
        shape = (d[:, 0] - d[:, 1:].mean(1)) / 100.0
        X2 = np.column_stack([np.ones(len(d)), d.mean(1) / 100.0, shape])
        b2, s2 = logit_fit(X2, y)
        for nm, bb, ss in zip(["intercept", "mean_d", "shape_d1_minus_mean_d2_d4"], b2, s2):
            reg.append({"version": v, "model": "B: win ~ mean(d) + shape (per 100)", "term": nm, "coef": r4(bb), "se": r4(ss), "n": len(d)})
        c = close
        b3, s3 = logit_fit(np.column_stack([np.ones(c.sum()), d[c].mean(1) / 100.0, shape[c]]), y[c])
        for nm, bb, ss in zip(["intercept", "mean_d", "shape_d1_minus_mean_d2_d4"], b3, s3):
            reg.append({"version": v, "model": "B on team_total_gap_le100", "term": nm, "coef": r4(bb), "se": r4(ss), "n": int(c.sum())})
    write("recompute_2_top_slot.csv",
          "Top slot (rank 1): among matches in which the two teams' total ratings differ by at most 100, the win rate of the side "
          "with the higher top slot when the rank-1 gap is 150 / 200 / 300 or more (Wilson 95% interval); "
          "subset=others_all_opp_higher means the opponents are higher in all three other positions.", rows)
    write("recompute_2_top_slot_logit.csv",
          "Logistic regression (Newton's method in numpy); the dependent variable is whether Allies won; "
          "d = position gaps by rank, Allies - Axis (per 100 points). "
          "The shape term = d1 - (d2+d3+d4)/3 is a linear combination of the four gaps and cannot go into the same model as the four gaps, "
          "so there is a separate model B: average rating gap + shape term.", reg)
    return rows, reg


# ------------------------------------------------------------------ 3. parties
def item3(Ds):
    rows = []
    for v, D in Ds.items():
        for rule, gid in (("loose_3h_2games", D["party"]), ("strict_3_in_a_row", D["party_strict"])):
            hasp = (gid > 0).any(2)                      # [N,2]
            N = len(hasp)
            p = hasp.mean()
            pvs = hasp[:, 0] ^ hasp[:, 1]
            pvp = hasp[:, 0] & hasp[:, 1]
            svs = ~hasp[:, 0] & ~hasp[:, 1]
            base = {"version": v, "party_rule": rule}
            row = dict(base, table="mix", n_matches=N, team_has_party_rate=r4(p))
            row.update(pr("party_vs_solo", pvs.sum(), N)); row["party_vs_solo_expected_if_ignored"] = r4(2 * p * (1 - p))
            row.update(pr("party_vs_party", pvp.sum(), N)); row["party_vs_party_expected_if_ignored"] = r4(p * p)
            row.update(pr("solo_vs_solo", svs.sum(), N)); row["solo_vs_solo_expected_if_ignored"] = r4((1 - p) ** 2)
            rows.append(row)
            ps = np.where(hasp[:, 0], 0, 1)              # which side the party is on in party vs solo matches
            sign = np.where(ps == 0, 1.0, -1.0)
            party_adv = sign * D["avgdiff"]              # average rating of the party side minus that of the solo side
            party_win = np.where(ps == 0, D["allies_win"], ~D["allies_win"])
            party_pred = np.where(ps == 0, D["elo_allies"], 1 - D["elo_allies"])
            for sub, m in (("party_vs_solo_all", pvs),
                           ("party_vs_solo_avg_gap_le25", pvs & (np.abs(D["avgdiff"]) <= 25)),
                           ("party_vs_solo_avg_gap_le25_avg8_1600plus", pvs & (np.abs(D["avgdiff"]) <= 25) & (D["avg8"] >= 1600)),
                           ("party_vs_solo_avg8_1600plus", pvs & (D["avg8"] >= 1600))):
                n = int(m.sum())
                row = dict(base, table=sub, n_matches=n,
                           party_minus_solo_avg_mean=r4(party_adv[m].mean()) if n else "",
                           party_minus_solo_avg_median=med(party_adv[m]),
                           party_pred_win_elo_mean=r4(party_pred[m].mean()) if n else "")
                row.update(pr("party_wins", party_win[m].sum(), n))
                row["flag"] = flag(n)
                rows.append(row)
    write("recompute_3_parties.csv",
          "Parties: the shares of party vs solo / party vs party / solo vs solo matches (by whether each team contains a party) "
          "and the shares expected if matchmaking \"ignored parties\" "
          "(when a share p of the teams contains a party: 2p(1-p), p^2, (1-p)^2); "
          "in party vs solo matches, how much higher the average rating of the party side is, its win rate and its Elo-predicted win rate; "
          "the win rate of the party side when the average rating gap between the two teams is within 25 (1600 and above listed separately). "
          "Both party definitions (loose and strict).", rows)
    return rows


# ------------------------------------------------------------------ 4. rating spread within a party
def item4(Ds):
    rows = []
    for v, D in Ds.items():
        old = D["old"]
        for rule, gid in (("loose_3h_2games", D["party"]), ("strict_3_in_a_row", D["party_strict"])):
            P = []   # (match, side, size, spread, has1600)
            for g in (1, 2):
                mm, ss = np.nonzero((gid == g).any(2))
                for m, s in zip(mm, ss):
                    r = old[m, s][gid[m, s] == g]
                    P.append((m, s, len(r), r.max() - r.min(), r.max() >= 1600))
            P = np.array(P, np.int64)
            spread = P[:, 3]
            groups = [("ALL", np.ones(len(P), bool))]
            for k in (2, 3, 4):
                groups.append((f"size_{k}", P[:, 2] == k))
            groups += [("has_member_1600plus", P[:, 4] == 1), ("no_member_1600plus", P[:, 4] == 0)]
            for nm, m in groups:
                n = int(m.sum())
                row = {"version": v, "party_rule": rule, "table": "spread", "group": nm, "n_parties": n,
                       "spread_median": med(spread[m]), "spread_p90": r4(np.percentile(spread[m], 90)) if n else ""}
                for th in (300, 500, 750, 1000):
                    row.update(pr(f"spread_gt{th}", (spread[m] > th).sum(), n))
                row["flag"] = flag(n)
                rows.append(row)
            win = np.where(P[:, 1] == 0, D["allies_win"][P[:, 0]], ~D["allies_win"][P[:, 0]])
            for nm, m in (("spread_le300", spread <= 300), ("spread_300_500", (spread > 300) & (spread <= 500)),
                          ("spread_gt500", spread > 500)):
                n = int(m.sum())
                mp = D["maxpos"][P[m, 0]]
                row = {"version": v, "party_rule": rule, "table": "by_spread_group", "group": nm, "n_parties": n,
                       "max_pos_gap_median": med(mp)}
                row.update(pr("match_all_pos_le150", (mp <= 150).sum(), n))
                row.update(pr("party_wins", win[m].sum(), n))
                row["flag"] = flag(n)
                rows.append(row)
    write("recompute_4_party_spread.csv",
          "Rating spread within a party (highest rating - lowest rating of its members): median, 90th percentile and the share "
          "above 300 / 500 / 750 / 1000, split by party size and by whether the party has a member rated 1600 or above; "
          "grouped by this spread: the share of the parties' matches with all four position gaps within 150, the median largest position gap, "
          "and the party's win rate. Each party is counted once per match.", rows)
    return rows


# ------------------------------------------------------------------ 5. before / after the official November adjustments
def item5(Ds):
    rows = []

    def stat(row, m):
        n = int(m.sum())
        gap = (D["hi"] - D["lo"])[m]
        row.update(n_matches=n, hi_minus_lo_median=med(gap))
        row.update(pr("hi_minus_lo_ge800", (gap >= 800).sum(), n))
        row.update(pr("all_pos_le150", (D["maxpos"][m] <= 150).sum(), n))
        row["flag"] = flag(n)
        rows.append(row)
    D = Ds["v3.0"]
    day = D["start"] // 86400 * 86400
    hour = (D["start"] % 86400) // 3600
    for dd in np.unique(day):
        ds = dt.datetime.fromtimestamp(int(dd), UTC).strftime("%Y-%m-%d")
        for win_name, hm in (("all_day", np.ones(len(hour), bool)), ("UTC12-14", (hour >= 12) & (hour < 14)),
                             ("UTC04-06", (hour >= 4) & (hour < 6))):
            stat({"version": "v3.0", "table": "daily", "date": ds, "window": win_name}, (day == dd) & hm)
    per = [("1105-1108", ts(2026, 11, 5), ts(2026, 11, 9)), ("1109-1112", ts(2026, 11, 9), ts(2026, 11, 13)),
           ("1113-", ts(2026, 11, 13), ts(2026, 11, 18))]
    for nm, a, b in per:
        m = (D["start"] >= a) & (D["start"] < b)
        stat({"version": "v3.0", "table": "period", "date": nm, "window": "all_day"}, m)
        stat({"version": "v3.0", "table": "period_hi1600plus", "date": nm, "window": "all_day"}, m & (D["hi"] >= 1600))
    D = Ds["v2.2.5"]
    stat({"version": "v2.2.5", "table": "reference", "date": "0129-0331", "window": "all_day"}, np.ones(len(D["hi"]), bool))
    stat({"version": "v2.2.5", "table": "reference_hi1600plus", "date": "0129-0331", "window": "all_day"}, D["hi"] >= 1600)
    write("recompute_5_november_changes.csv",
          "Before / after the official November adjustments: by day (from 11-05) and for two time windows per day (UTC 12:00-14:00 and 04:00-06:00), "
          "the median match spread (highest minus lowest rating in a match), the share of matches in which it is 800 or more, and "
          "the share with all four position gaps within 150; also summarised over three periods, 11-05 to 11-08 / 11-09 to 11-12 / 11-13 onward, "
          "with a separate row for matches whose highest rating is 1600 or above; 2.2.5 as a whole serves as the reference.", rows)
    return rows


def main():
    Ds = {}
    for v in VERSIONS:
        Ds[v] = load(v)
        derive(Ds[v])
    item1(Ds)
    item2(Ds)
    item3(Ds)
    item4(Ds)
    item5(Ds)


if __name__ == "__main__":
    main()
