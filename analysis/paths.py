# -*- coding: utf-8 -*-
"""Where the scripts read and write.

Everything is relative to the repository root. Three environment variables can move things elsewhere:

  COH3_DATA_DIR     working data: downloads, per-day tables, match tables, caches (default: <repo>/data)
  COH3_RAW_DIR      the downloaded daily match files only (default: <COH3_DATA_DIR>/raw)
  COH3_OUTPUT_DIR   result tables written by the scripts (default: <repo>/output)

`data/` and `output/` are not tracked by git. Files under `data/` contain player ids from the open data and
must not be committed; files under `output/` are aggregate tables with the same names as those in `results/`.
"""
import os

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA = os.path.abspath(os.environ.get("COH3_DATA_DIR") or os.path.join(REPO, "data"))
RAW = os.path.abspath(os.environ.get("COH3_RAW_DIR") or os.path.join(DATA, "raw"))
DAILY = os.path.join(DATA, "daily")        # one slim table per day, one row per player record
TABLES = os.path.join(DATA, "tables")      # one row per match
WORK = os.path.join(DATA, "work")          # caches and intermediate files
OUT = os.path.abspath(os.environ.get("COH3_OUTPUT_DIR") or os.path.join(REPO, "output"))

MATCH_TABLE = os.path.join(TABLES, "match_table_{mode}.csv.gz")       # mode = 4v4 / 3v3
MATCHES_COMPACT = os.path.join(TABLES, "matches_compact.csv.gz")      # simulator input


def out_dir(name):
    """Create and return <output>/<name>."""
    path = os.path.join(OUT, name)
    os.makedirs(path, exist_ok=True)
    return path


def ensure(*dirs):
    for d in dirs:
        os.makedirs(d, exist_ok=True)
