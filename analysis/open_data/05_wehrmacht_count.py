# -*- coding: utf-8 -*-
"""Analysis A: number of Wehrmacht players on the Axis team and Axis win rate, controlling for the rating gap.
Data source: coh3stats.com open data

Usage (from the repository root):  python analysis/open_data/05_wehrmacht_count.py
Output: output/wehrmacht_count/wehrmacht_count_winrate.csv (long format; the "table" column tells the
sub-tables apart)
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

from common import BAND_NAMES, logit_fit, wilson

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

t = pd.read_csv(P.MATCH_TABLE.format(mode="4v4"),
                usecols=["patch", "n_wehrmacht", "axis_win", "rating_gap", "band", "avg_rating_all"],
                dtype={"patch": str, "band": str})

SCOPES = {
    "pooled(v2.1.5-2.1.7,v2.2.5,v2.4)": ["v2.1.5-2.1.7", "v2.2.5", "v2.4"],
    "v2.5": ["v2.5"],
    "v3.0": ["v3.0"],
}
MIN_N = 100   # anything with fewer matches than this is flagged "undetermined"
rows = []


def flag(n, p, n0, p0, is_base):
    """Compare with the 2-Wehrmacht group of the same band and return the flag"""
    if n < MIN_N:
        return "undetermined_small_n", float("nan")
    if is_base or n0 < MIN_N:
        return "", float("nan")
    d = p - p0
    se = math.sqrt(p * (1 - p) / n + p0 * (1 - p0) / n0)
    if abs(d) < 1.96 * se:
        return "undetermined_diff_from_2_within_margin", 100 * d
    return "", 100 * d


def balance_table(d, scope, lim):
    if lim is None:
        name = "win_rate_all_matches"
    else:
        name = f"win_rate_balanced_gap_lt{lim}"
        d = d[d["rating_gap"].abs() < lim]
    for band in BAND_NAMES + ["ALL"]:
        b = d if band == "ALL" else d[d["band"] == band]
        g0 = b[b["n_wehrmacht"] == 2]
        n0 = len(g0)
        p0 = g0["axis_win"].mean() if n0 else float("nan")
        for k in range(5):
            g = b[b["n_wehrmacht"] == k]
            n, w = len(g), int(g["axis_win"].sum())
            p, lo, hi = wilson(w, n)
            fl, dd = flag(n, p, n0, p0, k == 2) if n else ("undetermined_no_matches", float("nan"))
            rows.append({"table": name, "scope": scope, "band": band, "n_wehrmacht": k, "n_matches": n,
                         "axis_win_rate_pct": round(100 * p, 2) if n else "",
                         "ci_lo_pct": round(100 * lo, 2) if n else "",
                         "ci_hi_pct": round(100 * hi, 2) if n else "",
                         "diff_from_2_wehrmacht_pts": "" if dd != dd else round(dd, 2),
                         "flag": fl})


def diff_table(d, scope):
    for band in BAND_NAMES + ["ALL"]:
        b = d if band == "ALL" else d[d["band"] == band]
        for k in range(5):
            g = b.loc[b["n_wehrmacht"] == k, "rating_gap"]
            n = len(g)
            m = g.mean() if n else float("nan")
            se = g.std(ddof=1) / math.sqrt(n) if n > 1 else float("nan")
            rows.append({"table": "rating_gap_axis_minus_allies", "scope": scope, "band": band,
                         "n_wehrmacht": k, "n_matches": n,
                         "rating_gap_mean": "" if m != m else round(m, 2),
                         "rating_gap_lo": "" if se != se else round(m - 1.96 * se, 2),
                         "rating_gap_hi": "" if se != se else round(m + 1.96 * se, 2),
                         "rating_gap_median": "" if n == 0 else round(float(g.median()), 2),
                         "flag": "undetermined_small_n" if n < MIN_N else ""})


def regress(d, scope, band_label, use_band, versions):
    """axis_win ~ rating gap (per 100 points) + number of Wehrmacht players (categorical, base 2) [+ band] [+ patch]"""
    n = len(d)
    if n < 500:
        rows.append({"table": "logit", "scope": scope, "band": band_label, "n_matches": n,
                     "flag": "undetermined_small_n_no_regression"})
        return
    cols = [np.ones(n), d["rating_gap"].to_numpy() / 100.0]
    names = ["intercept", "rating_gap_per_100"]
    wk = d["n_wehrmacht"].to_numpy()
    kcols = {}
    for k in (0, 1, 3, 4):
        if (wk == k).sum() == 0:
            continue
        kcols[k] = len(cols)
        cols.append((wk == k).astype(float))
        names.append(f"wehrmacht_{k}_vs_2")
    if use_band:
        bands = [b for b in BAND_NAMES if (d["band"] == b).sum() > 0]
        base = "1100-1249" if "1100-1249" in bands else bands[0]
        for b in bands:
            if b == base:
                continue
            cols.append((d["band"] == b).to_numpy(dtype=float))
            names.append(f"band_{b}_vs_{base}")
    if len(versions) > 1:
        for v in versions[1:]:
            cols.append((d["patch"] == v).to_numpy(dtype=float))
            names.append(f"patch_{v}_vs_{versions[0]}")
    X = np.column_stack(cols)
    y = d["axis_win"].to_numpy(dtype=float)
    beta, se, ll = logit_fit(X, y)
    eta = X @ beta
    # Convert the coefficient of "k Wehrmacht players versus 2" into win-rate points:
    # holding everything else in each match fixed and changing only the number of Wehrmacht players
    # from 2 to k, how much does the predicted win rate change on average
    cur = np.zeros(n)
    for k, j in kcols.items():
        cur += X[:, j] * beta[j]
    base_eta = eta - cur

    def ame(bk):
        return 100 * float(np.mean(1 / (1 + np.exp(-(base_eta + bk))) - 1 / (1 + np.exp(-base_eta))))

    for j, nm in enumerate(names):
        r = {"table": "logit", "scope": scope, "band": band_label, "n_matches": n, "term": nm,
             "coef": round(float(beta[j]), 4), "se": round(float(se[j]), 4),
             "z": round(float(beta[j] / se[j]), 2)}
        for k, jj in kcols.items():
            if jj == j:
                r["n_wehrmacht"] = k
                r["effect_win_rate_pts"] = round(ame(beta[j]), 2)
                a, b = ame(beta[j] - 1.96 * se[j]), ame(beta[j] + 1.96 * se[j])
                r["effect_lo_pts"], r["effect_hi_pts"] = round(a, 2), round(b, 2)
                nk = int((wk == k).sum())
                r["n_matches_with_count"] = nk
                if nk < MIN_N:
                    r["flag"] = "undetermined_small_n"
                elif abs(beta[j]) < 1.96 * se[j]:
                    r["flag"] = "undetermined_within_margin"
        if nm.startswith("rating_gap"):
            r["effect_win_rate_pts"] = round(100 * float(np.mean(
                1 / (1 + np.exp(-(eta + beta[j]))) - 1 / (1 + np.exp(-eta)))), 2)
        rows.append(r)


for scope, vers in SCOPES.items():
    d = t[t["patch"].isin(vers)]
    present = [v for v in vers if (d["patch"] == v).sum() > 0]
    print(scope, "matches", len(d), "patches present", present)
    if len(d) == 0:
        continue
    scope_label = scope if len(present) == len(vers) else f"{scope}[only_present:{','.join(present)}]"
    balance_table(d, scope_label, None)
    balance_table(d, scope_label, 25)
    balance_table(d, scope_label, 50)
    regress(d, scope_label, "ALL", True, present)
    for band in BAND_NAMES:
        regress(d[d["band"] == band], scope_label, band, False, present)
    diff_table(d, scope_label)

cols = ["table", "scope", "band", "n_wehrmacht", "n_matches", "axis_win_rate_pct", "ci_lo_pct", "ci_hi_pct",
        "diff_from_2_wehrmacht_pts", "term", "coef", "se", "z", "effect_win_rate_pts", "effect_lo_pts",
        "effect_hi_pts", "n_matches_with_count", "rating_gap_mean", "rating_gap_lo", "rating_gap_hi",
        "rating_gap_median", "flag"]
out = pd.DataFrame(rows)
for c in cols:
    if c not in out:
        out[c] = ""
out = out[cols]
out["n_wehrmacht"] = out["n_wehrmacht"].astype("Int64")
out["n_matches_with_count"] = out["n_matches_with_count"].astype("Int64")
out.to_csv(os.path.join(P.out_dir("wehrmacht_count"), "wehrmacht_count_winrate.csv"), index=False, encoding="utf-8-sig")
print("wrote wehrmacht_count_winrate.csv,", len(out), "rows")
