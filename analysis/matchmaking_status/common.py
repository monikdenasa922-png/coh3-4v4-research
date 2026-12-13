# -*- coding: utf-8 -*-
"""Shared constants, statistics helpers and readers / writers.
Data source: coh3stats.com open data"""
import csv
import datetime as dt
import gzip
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

UTC = dt.timezone.utc
SOURCE_LINE = "# Data source: coh3stats.com open data"

OUT = os.path.join(P.OUT, "matchmaking_status")  # result tables
WORK = os.path.join(P.WORK, "matchmaking_status")  # intermediate files (contain player ids; not committed)
RAW = P.RAW

MT_4V4 = 23                                      # 4v4 automatch (for the basis see DATA_SOURCES.md)
RACE = {137123: "wehrmacht", 198437: "dak", 129494: "us", 203852: "british"}
AXIS = (137123, 198437)
ALLIES = (129494, 203852)
REGION = {2074389: "Europe", 2074390: "North America", 2074436: "Middle East",
          2074437: "Asia", 2074438: "South America", 2074440: "Oceania",
          2074441: "Africa", 2074442: "Unknown"}


def day_ts(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp())


def date_of(ts):
    return dt.datetime.fromtimestamp(int(ts), UTC).strftime("%Y-%m-%d")


FIRST_DAY = day_ts(2026, 10, 29)
LAST_DAY = day_ts(2026, 11, 18)                  # the original last day (inclusive)
D_1105 = day_ts(2026, 11, 5)
D_1109 = day_ts(2026, 11, 9)
D_1113 = day_ts(2026, 11, 13)
D_1117 = day_ts(2026, 11, 17)

# Four periods (by the UTC date of the match start time, first and last day inclusive)
PERIODS = [
    ("P0_1029-1104_pre3.0", FIRST_DAY, D_1105),
    ("P1_1105-1108", D_1105, D_1109),
    ("P2_1109-1112", D_1109, D_1113),
    ("P3_1113-1118", D_1113, LAST_DAY + 86400),
]


def period_of(start):
    out = np.full(len(start), "", dtype=object)
    for name, a, b in PERIODS:
        out[(start >= a) & (start < b)] = name
    return out


# Rating bands: by rating, lower edge inclusive, upper edge exclusive
BAND_EDGES = [1000, 1200, 1400, 1600, 1800]
BAND_NAMES = ["<1000", "1000-1199", "1200-1399", "1400-1599", "1600-1799", "1800+"]


def band_of(x):
    idx = np.searchsorted(BAND_EDGES, np.asarray(x, dtype=float), side="right")
    return np.array(BAND_NAMES, dtype=object)[idx]


def wilson(k, n, z=1.959964):
    """Wilson 95% interval; returns (rate, lower bound, upper bound); returns nan when n=0"""
    if n == 0:
        return (float("nan"),) * 3
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def pr(prefix, k, n, with_n=False):
    """A group of proportion columns: <prefix>_k, (optionally _n), _rate, _lo, _hi (Wilson 95% interval)"""
    k, n = int(k), int(n)
    p, lo, hi = wilson(k, n)
    out = {f"{prefix}_k": k}
    if with_n:
        out[f"{prefix}_n"] = n
    out.update({f"{prefix}_rate": r4(p), f"{prefix}_lo": r4(lo), f"{prefix}_hi": r4(hi)})
    return out


def flag(n, small=100):
    """Mark groups that have too few matches"""
    return "undetermined_small_n" if n < small else ""


def r4(x):
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 4)


def r1(x):
    return "" if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), 1)


def med(a):
    a = np.asarray(a)
    return r1(np.median(a)) if a.size else ""


def q(a, p):
    a = np.asarray(a)
    return r1(np.percentile(a, p)) if a.size else ""


def logit_fit(X, y, max_iter=60, tol=1e-10):
    """Logistic regression (Newton's method). X already contains the intercept column. Returns (coefficients, standard errors)"""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    beta = np.zeros(X.shape[1])
    for _ in range(max_iter):
        p = 1.0 / (1.0 + np.exp(-(X @ beta)))
        w = p * (1 - p)
        step = np.linalg.solve(X.T @ (X * w[:, None]), X.T @ (y - p))
        beta = beta + step
        if np.max(np.abs(step)) < tol:
            break
    p = 1.0 / (1.0 + np.exp(-(X @ beta)))
    w = p * (1 - p)
    se = np.sqrt(np.diag(np.linalg.inv(X.T @ (X * w[:, None]))))
    return beta, se


def write_table(name, description, rows, gz=False):
    """Write a result table. The first two lines are comments: the data source and a one-line description; the
    English column names and the data start on the third line.
    rows is a list of dicts; the columns are the union of the keys of all dicts (in order of first appearance)."""
    cols = []
    seen = set()
    for r in rows:
        for k in r:
            if k not in seen:
                seen.add(k)
                cols.append(k)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    op = (lambda: gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=6)) if gz \
        else (lambda: open(path, "w", encoding="utf-8-sig", newline=""))
    with op() as f:
        f.write(SOURCE_LINE + "\n")
        f.write("# " + description.replace("\n", " ") + "\n")
        w = csv.DictWriter(f, fieldnames=cols, restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {name}: {len(rows)} rows, {len(cols)} columns", flush=True)
    return path


class Data:
    pass


def derive(old):
    """old[N,2,4]: each team sorted by pre-match rating from high to low (0 = Allies, 1 = Axis). Returns the per-match metrics"""
    N = old.shape[0]
    o = Data()
    o.d = old[:, 0, :] - old[:, 1, :]               # position gaps, Allies minus Axis
    o.absd = np.abs(o.d)
    o.max_pos = o.absd.max(1)                        # largest position gap
    o.sum_abs = o.absd.sum(1)                        # sum of the absolute position gaps
    o.mean_a = old[:, 0, :].mean(1)
    o.mean_x = old[:, 1, :].mean(1)
    o.signed_avg = o.mean_a - o.mean_x
    o.avg_gap = np.abs(o.signed_avg)                 # average rating gap
    o.acc150 = o.max_pos <= 150
    o.acc100 = o.max_pos <= 100
    o.spread_team = old[:, :, 0] - old[:, :, 3]      # team spread [N,2]
    flat = old.reshape(N, 8)
    o.spread_all = flat.max(1) - flat.min(1)         # match spread
    o.avg8 = flat.mean(1)
    return o


def load():
    z = np.load(os.path.join(WORK, "matches.npz"))
    D = Data()
    for k in z.files:
        setattr(D, k, z[k])
    D.N = len(D.start)
    m = derive(D.old)
    for k, v in vars(m).items():
        setattr(D, k, v)
    D.band = band_of(D.avg8)
    D.period = period_of(D.start)
    D.day = (D.start // 86400) * 86400
    D.hour = (D.start % 86400) // 3600
    D.data_end = int(D.day.max()) + 86400            # the data covers up to this moment (exclusive)
    return D
