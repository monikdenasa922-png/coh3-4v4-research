# -*- coding: utf-8 -*-
"""Calibrate WIDE_MM_BOOST: how many points to add to each wide-party member for matchmaking (the matchmaking
boost) so that the win rate of wide parties is brought down to WIDE_TARGET_WIN.
Data source: coh3stats.com open data

Method:
1. All 4v4 automatch matches: logistic regression of the result on the average rating gap between the two teams
   (per 100 points), which gives the net rating-gap coefficient b1 (plus an Allies / Axis intercept b0).
2. Find the sides that have a wide party (highest minus lowest rating within the party exceeds
   PARTY_SPREAD_LIMIT) and compute their actual win rate and the Elo-predicted win rate from the average ratings.
3. On these matches, with b0 and b1 fixed, estimate only one "extra advantage of wide parties" a:
       logit P(wide side wins) = a + b0*(wide side is Allies ? 1 : -1) + b1 * average rating gap of the wide side / 100
   a is "how much higher their actual win rate is than the one predicted from the average ratings" (in log-odds).
4. Under the new rule matches are made on the ratings after the boost, so after the boost the two teams' average
   ratings are roughly equal; the true average rating gap is then about -k*X/4 (k = size of the wide party).
   Expected win rate = sigmoid(a + b0*side - b1*k*X/400). Solve for X such that the mean expected win rate of
   the wide sides = WIDE_TARGET_WIN.
   Also given: the X needed for each party size separately, and the X "without the part beyond the prediction,
   using the net rating-gap coefficient only".

Party inference is the same as in recompute.py (2 matches within 3 hours = loose party definition, 3 in a row =
strict party definition). The default value is taken from 3.0 with the strict party definition.
Usage (from the repository root):  python analysis/recompute/calibrate_wide.py
Output: output/recompute/wide_boost_calibration.csv
"""
import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "matchmaking"))
import recompute as RC                       # noqa: E402
from matchmaker import DEFAULT               # noqa: E402


def sig(x):
    return 1 / (1 + np.exp(-x))


def logit(p):
    return math.log(p / (1 - p))


def fit_offset(y, offset, iters=50):
    """Estimate only one intercept a: logit P = a + offset."""
    a = 0.0
    for _ in range(iters):
        p = sig(a + offset)
        step = (y - p).sum() / (p * (1 - p)).sum()
        a += step
        if abs(step) < 1e-12:
            break
    p = sig(a + offset)
    return a, 1 / math.sqrt((p * (1 - p)).sum())


def solve_x(a, b0s, b1, k, target):
    """Solve for X: mean sigmoid(a + b0s - b1*k*X/400) = target (bisection)."""
    lo, hi = -2000.0, 4000.0
    for _ in range(100):
        mid = (lo + hi) / 2
        if sig(a + b0s - b1 * k * mid / 400).mean() > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def main():
    target = DEFAULT.WIDE_TARGET_WIN
    limit = DEFAULT.PARTY_SPREAD_LIMIT
    rows = []
    for v in ("v3.0", "v2.2.5"):
        D = RC.load(v)
        RC.derive(D)
        y_all = D["allies_win"].astype(float)
        X = np.column_stack([np.ones(len(y_all)), D["avgdiff"] / 100.0])
        (b0, b1), (se0, se1) = RC.logit_fit(X, y_all)
        old = D["old"]
        for rule, gid in (("strict_3_in_a_row", D["party_strict"]), ("loose_3h_2games", D["party"])):
            ys, sides, xs, ks, elo = [], [], [], [], []
            for g in (1, 2):
                mm, ss = np.nonzero((gid == g).any(2))
                for m, s in zip(mm, ss):
                    r = old[m, s][gid[m, s] == g]
                    if r.max() - r.min() <= limit:
                        continue
                    sign = 1 if s == 0 else -1
                    ys.append(D["allies_win"][m] if s == 0 else not D["allies_win"][m])
                    sides.append(sign)
                    xs.append(sign * D["avgdiff"][m])
                    ks.append(len(r))
                    elo.append(D["elo_allies"][m] if s == 0 else 1 - D["elo_allies"][m])
            y = np.array(ys, float); side = np.array(sides, float); x = np.array(xs); k = np.array(ks); elo = np.array(elo)
            a, se_a = fit_offset(y, b0 * side + b1 * x / 100)
            b0s = b0 * side
            x_all = solve_x(a, b0s, b1, k, target)
            x_noexcess = solve_x(0.0, b0s, b1, k, target)
            p_lo, plo, phi = RC.wilson(int(y.sum()), len(y))
            row = {"version": v, "party_rule": rule, "spread_limit": limit, "n_wide_party_sides": len(y),
                   "actual_win_rate": RC.r4(p_lo), "actual_win_lo": RC.r4(plo), "actual_win_hi": RC.r4(phi),
                   "elo_pred_mean": RC.r4(elo.mean()), "regression_pred_mean_a0": RC.r4(sig(b0s + b1 * x / 100).mean()),
                   "wide_avg_minus_opp_avg_mean": RC.r4(x.mean()),
                   "b0_side_intercept": RC.r4(b0), "b1_per_100_avg_gap": RC.r4(b1), "b1_se": RC.r4(se1),
                   "excess_a_logodds": RC.r4(a), "excess_a_se": RC.r4(se_a),
                   "target_win": target, "boost_per_member_all_sizes": round(x_all, 1),
                   "boost_per_member_without_excess": round(x_noexcess, 1)}
            for kk in (2, 3, 4):
                s = k == kk
                row[f"n_size{kk}"] = int(s.sum())
                if s.sum():
                    row[f"win_size{kk}"] = RC.r4(y[s].mean())
                    row[f"boost_size{kk}"] = round(solve_x(a, b0s[s], b1, k[s], target), 1)
            rows.append(row)
            print(row, flush=True)
    RC.write("wide_boost_calibration.csv",
             "Calibration of the matchmaking boost for wide parties: actual win rate, Elo prediction, the net rating-gap regression "
             "coefficient b1, the part beyond the prediction a (log-odds), "
             "and how many points must be added to each member to bring the win rate of the wide side down to the target "
             "(one value solved over all party sizes together, plus a separate value for each party size and a value that leaves out "
             "the part beyond the prediction).", rows)


if __name__ == "__main__":
    main()
