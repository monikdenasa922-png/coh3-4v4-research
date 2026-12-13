# -*- coding: utf-8 -*-
"""Analysis A2: recompute the 95% intervals of the win-rate differences in analysis A (independent, clustered
by day, clustered by player; the widest is adopted).
Data source: coh3stats.com open data

Only the intervals are recomputed; the model and the point estimates are not changed. The model is exactly
the one in 05_wehrmacht_count.py:
    axis_win ~ rating gap (per 100 points) + number of Wehrmacht players (categorical, base 2) [+ band] [+ patch]

Three ways to compute the interval:
    A. independent   every match is independent; uses the model covariance matrix (this adds the error of the
                     other coefficients and the correlation between coefficients)
    B. by day        clustered by the UTC date of the match start; the critical value comes from the
                     t distribution (degrees of freedom = number of days - 1)
    C. by player     clustered by player (8 players per match, each counted once, then the self term that
                     was added 7 times too often is subtracted)
Adopted interval = the widest of the three.

Usage (from the repository root):  python analysis/open_data/07_wehrmacht_count_intervals.py
Run 05_wehrmacht_count.py first (the point estimates are checked against its table cell by cell).
Output: output/wehrmacht_count/wehrmacht_count_intervals.csv
The checks (point estimates, gradient, dummy switching) and a day-bootstrap comparison with method B are
printed to the console.
No player ids appear in the output.
"""
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import pandas as pd

from common import BAND_NAMES, logit_fit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

_OUT = P.out_dir("wehrmacht_count")
OUT_CSV = os.path.join(_OUT, "wehrmacht_count_intervals.csv")
OLD_CSV = os.path.join(_OUT, "wehrmacht_count_winrate.csv")

SCOPES = {
    "pooled(v2.1.5-2.1.7,v2.2.5,v2.4)": ["v2.1.5-2.1.7", "v2.2.5", "v2.4"],
    "v2.5": ["v2.5"],
    "v3.0": ["v3.0"],
}
MIN_N = 100          # a Wehrmacht count with fewer matches than this is flagged "undetermined"
MIN_FIT = 500        # no regression with fewer matches than this (same as in 05)
CONTRASTS = [(0, 2), (1, 2), (3, 2), (4, 2), (4, 0)]   # (a, b): a Wehrmacht players versus b
Z = 1.959964
BOOT_REPS = 300
BOOT_SEED = 20261119
ID_COLS = [f"{s}{i}_profile_id" for s in ("axis", "allies") for i in range(1, 5)]

# Used when scipy is not installed (97.5% quantile of the t distribution, degrees of freedom -> critical
# value; computed with scipy 1.18)
T_TABLE = {12: 2.1788, 61: 1.9996, 74: 1.9925, 77: 1.9913, 98: 1.9845, 214: 1.9711}
try:
    from scipy import stats as _st

    def t_crit(df):
        return float(_st.t.ppf(0.975, df))
except ImportError:  # pragma: no cover
    def t_crit(df):
        if df in T_TABLE:
            return T_TABLE[df]
        if df >= 200:
            return 1.9720
        raise SystemExit(f"scipy is not installed and {df} degrees of freedom is not in the built-in table; "
                         f"please add it")


def sigmoid(x):
    return 1.0 / (1.0 + np.exp(-x))


# ----------------------------------------------------------------------------
# Design matrix (column by column the same as regress in 05_wehrmacht_count.py)
# ----------------------------------------------------------------------------
def design(d, use_band, versions):
    """Returns X, names, kcols (k Wehrmacht players -> column index)"""
    n = len(d)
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
    return np.column_stack(cols), names, kcols


def switch_to(X, kcols, a):
    """Switch the four Wehrmacht-count dummies as a group to the values for a players (all four are 0 when a=2)"""
    Xa = X.copy()
    for k, j in kcols.items():
        Xa[:, j] = 1.0 if k == a else 0.0
    return Xa


def contrast_value(X, kcols, beta, a, b, w=None):
    """Win-rate difference of a players versus b players (probability units, not multiplied by 100).
    w is a per-match weight (used by the bootstrap)"""
    pa = sigmoid(switch_to(X, kcols, a) @ beta)
    pb = sigmoid(switch_to(X, kcols, b) @ beta)
    diff = pa - pb
    return float(np.average(diff, weights=w)) if w is not None else float(diff.mean())


def contrast_grad(X, kcols, beta, a, b):
    """Analytic gradient of the win-rate difference with respect to the coefficients:
    (1/n) * sum [pa(1-pa) xa - pb(1-pb) xb]"""
    Xa, Xb = switch_to(X, kcols, a), switch_to(X, kcols, b)
    pa, pb = sigmoid(Xa @ beta), sigmoid(Xb @ beta)
    return (Xa * (pa * (1 - pa))[:, None] - Xb * (pb * (1 - pb))[:, None]).mean(axis=0)


def contrast_grad_numeric(X, kcols, beta, a, b, h=1e-5):
    g = np.zeros(len(beta))
    for j in range(len(beta)):
        bp, bm = beta.copy(), beta.copy()
        bp[j] += h
        bm[j] -= h
        g[j] = (contrast_value(X, kcols, bp, a, b) - contrast_value(X, kcols, bm, a, b)) / (2 * h)
    return g


# ----------------------------------------------------------------------------
# Three covariance matrices
# ----------------------------------------------------------------------------
def cov_three_ways(X, y, p, V0, day_idx, n_days, pid_inv, n_players):
    """Returns (V_A, V_B, V_C, V_C without subtracting the self term)"""
    s = X * (y - p)[:, None]                       # score vector s_i of every match
    P = X.shape[1]
    # B. by day
    S_day = np.zeros((n_days, P))
    for j in range(P):
        S_day[:, j] = np.bincount(day_idx, weights=s[:, j], minlength=n_days)
    M_day = S_day.T @ S_day
    V_B = V0 @ M_day @ V0 * (n_days / (n_days - 1))
    # C. by player: each of the 8 profile_id columns is added once
    S_pl = np.zeros((n_players, P))
    for c in range(pid_inv.shape[1]):
        for j in range(P):
            S_pl[:, j] += np.bincount(pid_inv[:, c], weights=s[:, j], minlength=n_players)
    M_pl_full = S_pl.T @ S_pl
    self_term = s.T @ s
    M_pl = M_pl_full - 7.0 * self_term
    V_C = V0 @ M_pl @ V0
    V_C_nosub = V0 @ M_pl_full @ V0
    return V0, V_B, V_C, V_C_nosub


def se_of(g, V):
    v = float(g @ V @ g)
    return (math.sqrt(v) if v > 0 else float("nan")), v


# ----------------------------------------------------------------------------
# Read the data
# ----------------------------------------------------------------------------
t0 = time.time()
t = pd.read_csv(P.MATCH_TABLE.format(mode="4v4"),
                usecols=["start_utc", "patch", "n_wehrmacht", "axis_win", "rating_gap", "band"] + ID_COLS,
                dtype={"patch": str, "band": str})
t["date"] = t["start_utc"].str.slice(0, 10)
print(f"read the match table: {len(t):,} matches in {time.time() - t0:.1f} s")

# Data health check (missing profile_id, the same profile_id twice in one match)
pid_all = t[ID_COLS].to_numpy()
n_null = int(pd.isna(pid_all).sum())
srt = np.sort(pid_all, axis=1)
n_dup_rows = int((srt[:, 1:] == srt[:, :-1]).any(axis=1).sum())
dup_share = n_dup_rows / len(t)
print(f"missing profile_id: {n_null}; matches with a repeated profile_id: {n_dup_rows} ({100 * dup_share:.3f}%)")
if n_null > 0 or dup_share > 0.001:
    raise SystemExit("profile_id has missing values, or more than 0.1% of matches repeat a profile_id. Stopping.")

old = pd.read_csv(OLD_CSV, encoding="utf-8-sig", dtype=str)
old = old[(old["table"] == "logit") & old["n_wehrmacht"].notna()].copy()
old["n_wehrmacht"] = old["n_wehrmacht"].astype(int)
old_key = {(r["scope"], r["band"], r["n_wehrmacht"]): r for _, r in old.iterrows()}


# ----------------------------------------------------------------------------
# Check 4: synthetic data, confirm that the dummies are switched as a group
# ----------------------------------------------------------------------------
def test_switch():
    rng = np.random.default_rng(1)
    n = 2000
    fake = pd.DataFrame({
        "rating_gap": rng.normal(0, 60, n),
        "n_wehrmacht": rng.integers(0, 5, n),
        "axis_win": rng.integers(0, 2, n),
        "band": rng.choice(BAND_NAMES, n),
        "patch": rng.choice(["vA", "vB"], n),
    })
    X, names, kcols = design(fake, True, ["vA", "vB"])
    assert set(kcols) == {0, 1, 3, 4}, kcols
    js = [kcols[k] for k in (0, 1, 3, 4)]
    for a in range(5):
        Xa = switch_to(X, kcols, a)
        for k, j in kcols.items():
            want = 1.0 if k == a else 0.0
            assert np.all(Xa[:, j] == want), (a, k)
        assert np.all(Xa[:, js].sum(axis=1) == (0 if a == 2 else 1)), a
        others = [j for j in range(X.shape[1]) if j not in js]
        assert np.array_equal(Xa[:, others], X[:, others]), a
    for k, j in kcols.items():
        assert np.array_equal(X[:, j], (fake["n_wehrmacht"] == k).astype(float).to_numpy()), k
    return (f"synthetic data, {n} matches, {X.shape[1]} columns: switching to 0, 1, 3 or 4 players sets the "
            f"matching column to 1 and the other three to 0; switching to 2 players sets all four to 0; "
            f"the other columns are unchanged. Passed")


check4 = test_switch()
print("Check 4:", check4)

# ----------------------------------------------------------------------------
# Main loop
# ----------------------------------------------------------------------------
rows = []
check1 = []          # per cell: difference between the new and the old point estimate
check1_fail = []
check2 = None
check3 = []
fit_store = {}       # kept for the bootstrap


def run(d, scope, band_label, use_band, versions):
    global check2
    n = len(d)
    if n < MIN_FIT:
        for a, b in CONTRASTS:
            rows.append({"scope": scope, "band": band_label, "n_matches": n, "contrast": f"{a}_vs_{b}",
                         "new_flag": "undetermined_small_n_no_regression"})
        return
    X, names, kcols = design(d, use_band, versions)
    y = d["axis_win"].to_numpy(dtype=float)
    beta, se0, _ = logit_fit(X, y)
    p = sigmoid(X @ beta)
    w = p * (1 - p)
    V0 = np.linalg.inv(X.T @ (X * w[:, None]))
    day_codes, day_uni = pd.factorize(d["date"], sort=True)
    n_days = len(day_uni)
    pid = d[ID_COLS].to_numpy()
    uni, inv = np.unique(pid, return_inverse=True)
    pid_inv = inv.reshape(pid.shape)
    V_A, V_B, V_C, V_C_nosub = cov_three_ways(X, y, p, V0, day_codes, n_days, pid_inv, len(uni))
    tB = t_crit(n_days - 1)
    wk = d["n_wehrmacht"].to_numpy()
    counts = {k: int((wk == k).sum()) for k in range(5)}
    if band_label == "ALL":
        fit_store[scope] = dict(X=X, y=y, beta=beta, kcols=kcols, day_codes=day_codes, n_days=n_days, names=names)

    vals = {}
    for a, b in CONTRASTS:
        if (a != 2 and a not in kcols) or (b != 2 and b not in kcols):
            rows.append({"scope": scope, "band": band_label, "n_matches": n, "contrast": f"{a}_vs_{b}",
                         "n_matches_first": counts[a], "n_matches_second": counts[b],
                         "new_flag": "undetermined_no_matches"})
            continue
        est = contrast_value(X, kcols, beta, a, b)
        vals[(a, b)] = est
        g = contrast_grad(X, kcols, beta, a, b)
        seA, _ = se_of(g, V_A)
        seB, _ = se_of(g, V_B)
        seC, vC = se_of(g, V_C)
        note = ""
        if not vC > 0:
            seC, _ = se_of(g, V_C_nosub)
            note = "method C variance not positive; used the version without subtracting the self term"
        est100 = 100 * est
        ivs = {"A": (est100 - 100 * Z * seA, est100 + 100 * Z * seA),
               "B": (est100 - 100 * tB * seB, est100 + 100 * tB * seB),
               "C": (est100 - 100 * Z * seC, est100 + 100 * Z * seC)}
        widths = {k: v[1] - v[0] for k, v in ivs.items() if not math.isnan(v[0])}
        pick = max(widths, key=widths.get)
        lo, hi = ivs[pick]
        n_min = min(counts[a], counts[b]) if b != 2 else counts[a]
        if n_min < MIN_N:
            new_flag = "undetermined_small_n"
        elif lo <= 0 <= hi:
            new_flag = "undetermined_interval_contains_0"
        else:
            new_flag = ""
        r = {"scope": scope, "band": band_label, "n_matches": n, "contrast": f"{a}_vs_{b}",
             "n_matches_first": counts[a], "n_matches_second": counts[b], "win_rate_diff_pts": round(est100, 2),
             "a_lo": round(ivs["A"][0], 2), "a_hi": round(ivs["A"][1], 2),
             "b_lo": round(ivs["B"][0], 2), "b_hi": round(ivs["B"][1], 2),
             "c_lo": round(ivs["C"][0], 2), "c_hi": round(ivs["C"][1], 2),
             "adopted_lo": round(lo, 2), "adopted_hi": round(hi, 2), "adopted_method": pick,
             "se_ratio_b_over_a": round(seB / seA, 3), "se_ratio_c_over_a": round(seC / seA, 3),
             "new_flag": new_flag, "n_day_clusters": n_days, "note": note}
        if b == 2:
            o = old_key.get((scope, band_label, a))
            if o is None:
                check1_fail.append((scope, band_label, a, est100, None))
            else:
                r["old_lo"] = float(o["effect_lo_pts"])
                r["old_hi"] = float(o["effect_hi_pts"])
                r["old_flag"] = "" if pd.isna(o["flag"]) else o["flag"]
                diff = abs(round(est100, 2) - float(o["effect_win_rate_pts"]))
                check1.append(diff)
                if diff > 0.01 + 1e-9:
                    check1_fail.append((scope, band_label, a, round(est100, 2), float(o["effect_win_rate_pts"])))
        else:
            r["old_lo"] = r["old_hi"] = r["old_flag"] = ""
        rows.append(r)
    if (4, 0) in vals and (4, 2) in vals and (0, 2) in vals:
        check3.append((scope, band_label, 100 * vals[(4, 0)], 100 * (vals[(4, 2)] - vals[(0, 2)])))
    # Check 2: analytic gradient against numeric differences (only for the pooled scope, all bands)
    if scope.startswith("pooled") and band_label == "ALL":
        lines = []
        worst = 0.0
        for a, b in CONTRASTS:
            ga = contrast_grad(X, kcols, beta, a, b)
            gn = contrast_grad_numeric(X, kcols, beta, a, b)
            rel = np.abs(ga - gn) / np.maximum(np.abs(ga), 1e-12)
            worst = max(worst, float(rel.max()))
            lines.append((f"{a}_vs_{b}", float(rel.max()), float(np.abs(ga - gn).max())))
        check2 = (names, lines, worst)


for scope, vers in SCOPES.items():
    d = t[t["patch"].isin(vers)]
    present = [v for v in vers if (d["patch"] == v).sum() > 0]
    if len(d) == 0:
        continue
    scope_label = scope if len(present) == len(vers) else f"{scope}[only_present:{','.join(present)}]"
    t1 = time.time()
    run(d, scope_label, "ALL", True, present)
    for band in BAND_NAMES:
        run(d[d["band"] == band], scope_label, band, False, present)
    print(f"{scope_label}: {len(d):,} matches, 7 regressions in {time.time() - t1:.1f} s")

# Check 1: the point estimates must agree with the table written by 05
print(f"Check 1: {len(check1)} cells, largest difference {max(check1):.4f}")
if check1_fail:
    for f in check1_fail:
        print("  mismatch:", f)
    raise SystemExit("Check 1 failed. Stopping. No file was written.")

# Checks 2 and 3: console summary
if check2 is not None:
    names2, lines2, worst2 = check2
    print(f"Check 2: analytic gradient against central differences (pooled scope, all bands, {len(names2)} "
          f"coefficients, 5 contrasts): largest relative error {worst2:.2e} (expected below 1e-4)")
if check3:
    print(f"Check 3: 4_vs_0 against (4_vs_2 minus 0_vs_2), {len(check3)} cells: "
          f"largest absolute difference {max(abs(v - w) for _, _, v, w in check3):.2e} points")


# ----------------------------------------------------------------------------
# Day bootstrap (pooled scope, all bands; 4 players versus 2 and 4 players versus 0)
# ----------------------------------------------------------------------------
def weighted_logit(X, y, c, beta0, max_iter=50, tol=1e-9):
    """Logistic regression with integer weights (a weight c is the same as c copies of the match)"""
    beta = beta0.copy()
    for _ in range(max_iter):
        p = sigmoid(X @ beta)
        w = c * p * (1 - p)
        H = X.T @ (X * w[:, None])
        g = X.T @ (c * (y - p))
        step = np.linalg.solve(H, g)
        beta = beta + step
        if np.max(np.abs(step)) < tol:
            break
    return beta


merged_label = [k for k in fit_store if k.startswith("pooled")][0]
fs = fit_store[merged_label]
rng = np.random.default_rng(BOOT_SEED)
t1 = time.time()
boot = {(4, 2): [], (4, 0): []}
for r in range(BOOT_REPS):
    draw = rng.integers(0, fs["n_days"], fs["n_days"])
    cnt = np.bincount(draw, minlength=fs["n_days"]).astype(float)
    c = cnt[fs["day_codes"]]
    keep = c > 0
    Xk, yk, ck = fs["X"][keep], fs["y"][keep], c[keep]
    bb = weighted_logit(Xk, yk, ck, fs["beta"])
    for key in boot:
        boot[key].append(100 * contrast_value(Xk, fs["kcols"], bb, key[0], key[1], w=ck))
    if r == 9:
        print(f"first 10 bootstrap draws took {time.time() - t1:.1f} s, "
              f"estimated total {(time.time() - t1) * BOOT_REPS / 10 / 60:.1f} min")
boot_result = {}
for key, arr in boot.items():
    arr = np.array(arr)
    boot_result[f"{key[0]}_vs_{key[1]}"] = (float(np.percentile(arr, 2.5)), float(np.percentile(arr, 97.5)),
                                           float(arr.std(ddof=1)), float(arr.mean()))
print(f"{BOOT_REPS} bootstrap draws done in {time.time() - t1:.1f} s")

# ----------------------------------------------------------------------------
# Write the CSV
# ----------------------------------------------------------------------------
COLS = ["scope", "band", "n_matches", "contrast", "n_matches_first", "n_matches_second", "win_rate_diff_pts",
        "old_lo", "old_hi", "a_lo", "a_hi", "b_lo", "b_hi", "c_lo", "c_hi", "adopted_lo", "adopted_hi",
        "adopted_method", "se_ratio_b_over_a", "se_ratio_c_over_a", "old_flag", "new_flag", "n_day_clusters",
        "note"]
out = pd.DataFrame(rows)
for c in COLS:
    if c not in out:
        out[c] = ""
out = out[COLS]
for c in ("n_matches_first", "n_matches_second", "n_day_clusters"):
    out[c] = pd.to_numeric(out[c], errors="coerce").astype("Int64")
out.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
print("wrote", os.path.relpath(OUT_CSV, P.REPO), "with", len(out), "rows")

# ----------------------------------------------------------------------------
# Day bootstrap against method B: console summary
# ----------------------------------------------------------------------------
mm = out[(out["scope"] == merged_label) & (out["band"] == "ALL")].set_index("contrast")
print(f"Day bootstrap against method B ({merged_label}, all bands, {fs['n_days']} days, {BOOT_REPS} draws, "
      f"seed {BOOT_SEED}):")
for key, (lo, hi, sd, mean) in boot_result.items():
    r = mm.loc[key]
    seA_pts = (float(r["a_hi"]) - float(r["a_lo"])) / (2 * Z)
    seB_pts = float(r["se_ratio_b_over_a"]) * seA_pts
    print(f"  {key}: estimate {float(r['win_rate_diff_pts']):+.2f}; method B interval "
          f"{float(r['b_lo']):+.2f} ~ {float(r['b_hi']):+.2f} (standard error {seB_pts:.3f}); "
          f"bootstrap 2.5%~97.5% {lo:+.2f} ~ {hi:+.2f} (standard deviation {sd:.3f})")
boot_gap = max(max(abs(lo - float(mm.loc[k]["b_lo"])), abs(hi - float(mm.loc[k]["b_hi"])))
               for k, (lo, hi, sd, mean) in boot_result.items())
print(f"  largest difference between interval endpoints: {boot_gap:.2f} points")
print(f"total time {time.time() - t0:.1f} s")
