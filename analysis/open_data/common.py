# -*- coding: utf-8 -*-
"""Shared constants and statistics helpers.
Data source: coh3stats.com open data"""
import datetime as dt
import math

import numpy as np

UTC = dt.timezone.utc

# race_id -> faction (see DATA_SOURCES.md for the evidence)
RACE = {137123: "wehrmacht", 198437: "dak", 129494: "us", 203852: "british"}
AXIS = (137123, 198437)
ALLIES = (129494, 203852)
WEHR = 137123

# matchtype_id -> mode (see DATA_SOURCES.md for the evidence)
MT_AUTO = {20: "1v1", 21: "2v2", 22: "3v3", 23: "4v4"}
MT_NAME = {0: "custom", 5: "2v2_vs_ai", 6: "2v2_vs_ai", 7: "2v2_vs_ai", 8: "2v2_vs_ai",
           9: "3v3_vs_ai", 10: "3v3_vs_ai", 11: "3v3_vs_ai", 12: "3v3_vs_ai",
           13: "4v4_vs_ai", 14: "4v4_vs_ai", 15: "4v4_vs_ai", 16: "4v4_vs_ai",
           20: "1v1_automatch", 21: "2v2_automatch", 22: "3v3_automatch", 23: "4v4_automatch",
           101: "final_stand_coop"}


def ts(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp())


# Patch labels: assigned by the UTC date of the match start time (both ends inclusive).
# The leading "v" keeps spreadsheet software from reading the label as a number.
VERSIONS = [
    ("v2.1.5-2.1.7", ts(2025, 9, 11), ts(2025, 11, 27)),
    ("v2.2.5", ts(2026, 1, 29), ts(2026, 3, 31)),
    ("v2.4", ts(2026, 5, 14), ts(2026, 7, 28)),
    ("v2.5", ts(2026, 7, 29), ts(2026, 11, 4)),
    ("v3.0", ts(2026, 11, 5), ts(2099, 1, 1)),
]


def version_of(start):
    """start: numpy array of unix seconds -> array of patch labels"""
    out = np.full(len(start), "out_of_range", dtype=object)
    for name, a, b in VERSIONS:
        out[(start >= a) & (start < b + 86400)] = name
    return out


# Rating bands: the same as on the coh3stats site
BAND_EDGES = [800, 1100, 1250, 1400, 1600]
BAND_NAMES = ["0-799", "800-1099", "1100-1249", "1250-1399", "1400-1599", "1600+"]


def band_of(avg):
    idx = np.searchsorted(BAND_EDGES, np.asarray(avg, dtype=float), side="right")
    return np.array(BAND_NAMES, dtype=object)[idx]


def wilson(k, n, z=1.959964):
    """Wilson 95% interval; returns (proportion, lower, upper), or nan when n=0"""
    if n == 0:
        return (float("nan"),) * 3
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0.0, c - h), min(1.0, c + h)


def logit_fit(X, y, max_iter=50, tol=1e-10):
    """Logistic regression (Newton's method / IRLS). X already contains the intercept column.
    Returns (coefficients, standard errors, log-likelihood)"""
    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    beta = np.zeros(X.shape[1])
    for _ in range(max_iter):
        eta = X @ beta
        p = 1.0 / (1.0 + np.exp(-eta))
        w = p * (1 - p)
        H = X.T @ (X * w[:, None])
        g = X.T @ (y - p)
        step = np.linalg.solve(H, g)
        beta = beta + step
        if np.max(np.abs(step)) < tol:
            break
    eta = X @ beta
    p = 1.0 / (1.0 + np.exp(-eta))
    w = p * (1 - p)
    cov = np.linalg.inv(X.T @ (X * w[:, None]))
    se = np.sqrt(np.diag(cov))
    ll = float(np.sum(y * np.log(np.clip(p, 1e-300, 1)) + (1 - y) * np.log(np.clip(1 - p, 1e-300, 1))))
    return beta, se, ll
