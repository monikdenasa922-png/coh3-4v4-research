# -*- coding: utf-8 -*-
"""Download the coh3stats open match data (one file per UTC day).
Data source: coh3stats.com open data  https://coh3stats.com/other/open-data

Rules:
  - one file at a time, at least 3 seconds between two requests
  - files that are already downloaded are not downloaded again
  - on any response that is not 200 or not json (403, 429, a verification page, ...) stop at once:
    no retry, no other address
  - stop when the cumulative download size (uncompressed) exceeds the limit
Files are saved gzip-compressed (the content is identical to the original json) to save disk space.

Usage (from the repository root):
  python analysis/open_data/01_download.py            all five date groups
  python analysis/open_data/01_download.py 1,2        selected groups only
  python analysis/open_data/01_download.py 1 --only 2026-11-17    selected days only (to try it out)
Files go to data/raw/ (can be changed with the environment variable COH3_RAW_DIR); the log is data/download_log.csv.
The date ranges are fixed (see RANGES and DATA_SOURCES.md), so a rerun yields the same files.
"""
import csv
import datetime as dt
import gzip
import os
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # analysis/
import paths as P

_args = [a for a in sys.argv[1:]]
ONLY = None                    # --only 2026-11-17,2026-11-16: download only these dates (to try the script and the network)
if "--only" in _args:
    i = _args.index("--only")
    ONLY = set(_args[i + 1].split(","))
    del _args[i:i + 2]
GROUPS = [int(x) for x in (_args[0] if _args else "1,2,3,4,5").split(",")]
RAW = P.RAW
LOG = os.path.join(P.DATA, "download_log.csv")
STOP = os.path.join(P.DATA, "download_stopped.txt")
MISSING = os.path.join(P.DATA, "missing_dates.txt")
URL = "https://storage.coh3stats.com/matches/matches-{ts}.json"
GAP = 3.5                      # interval between two requests (seconds)
LIMIT_BYTES = 40 * 1024 ** 3   # limit on the cumulative uncompressed download size

UTC = dt.timezone.utc


def day_ts(y, m, d):
    return int(dt.datetime(y, m, d, tzinfo=UTC).timestamp())


RANGES = {
    1: (1793232000, 1794873600),  # 2026-10-29 ~ 2026-11-17 (3.0 and the week before it)
    2: (1769644800, 1774915200),  # 2026-01-29 ~ 2026-03-31 (2.2.5)
    3: (1778716800, 1785196800),  # 2026-05-14 ~ 2026-07-28 (2.4)
    4: (1757548800, 1764201600),  # 2025-09-11 ~ 2025-11-27 (2.1.5-2.1.7)
    5: (1785283200, 1793750400),  # 2026-07-29 ~ 2026-11-04 (2.5)
}


def have(ts):
    return os.path.exists(os.path.join(RAW, f"matches-{ts}.json.gz"))


def logged_bytes():
    tot = 0
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if r["http_status"] == "200":
                    tot += int(r["uncompressed_bytes"])
    return tot


def log(row):
    new = not os.path.exists(LOG)
    with open(LOG, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["downloaded_at_utc", "group", "date_utc", "timestamp", "http_status",
                        "uncompressed_bytes", "compressed_bytes", "elapsed_s"])
        w.writerow(row)


def stop(msg):
    with open(STOP, "w", encoding="utf-8") as f:
        f.write(msg + "\n")
    print("Stopped:", msg, flush=True)
    sys.exit(2)


def main():
    P.ensure(P.DATA, RAW)
    if os.path.exists(STOP):
        os.remove(STOP)
    total = logged_bytes()
    sess = requests.Session()
    last_req = 0.0
    miss = []
    for g in GROUPS:
        a, b = RANGES[g]
        for ts in range(a, b + 1, 86400):
            if have(ts):
                continue
            if ONLY is not None and dt.datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d") not in ONLY:
                continue
            if total > LIMIT_BYTES:
                stop(f"cumulative uncompressed download size {total/1024**3:.1f} GB exceeds the limit")
            date = dt.datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d")
            wait = GAP - (time.time() - last_req)
            if wait > 0:
                time.sleep(wait)
            url = URL.format(ts=ts)
            part = os.path.join(RAW, f"matches-{ts}.json.gz.part")
            t0 = time.time()
            n = 0
            status = None
            err = None
            skipped = False
            for attempt in range(3):   # retry only on network interruptions; never on an http error
                try:
                    with sess.get(url, stream=True, timeout=(30, 120)) as r:
                        status = r.status_code
                        ctype = r.headers.get("Content-Type", "")
                        if status == 404:
                            # the file for this day does not exist: record it and skip; stop after 3 consecutive days of 404
                            last_req = time.time()
                            log([dt.datetime.now(UTC).isoformat(timespec="seconds"),
                                 g, date, ts, status, 0, 0, round(time.time() - t0, 1)])
                            miss.append(date)
                            with open(MISSING, "a", encoding="utf-8") as mf:
                                mf.write(date + "\n")
                            print(f"group {g} {date}: file does not exist (404), skipped", flush=True)
                            if len(miss) >= 3 and all(
                                    (dt.date.fromisoformat(miss[-1]) - dt.date.fromisoformat(x)).days <= 2
                                    for x in miss[-3:]):
                                stop(f"404 on 3 consecutive days: {miss[-3:]}")
                            skipped = True
                            break
                        if status != 200 or "json" not in ctype:
                            head = r.raw.read(300, decode_content=True)
                            last_req = time.time()
                            log([dt.datetime.now(UTC).isoformat(timespec="seconds"),
                                 g, date, ts, status, 0, 0, round(time.time() - t0, 1)])
                            stop(f"{date} ({url}) returned http {status}, Content-Type={ctype!r}, "
                                 f"start of body={head[:200]!r}")
                        n = 0
                        first = b""
                        tail = b""
                        with gzip.open(part, "wb", compresslevel=6) as out:
                            for chunk in r.iter_content(chunk_size=1 << 20):
                                if not chunk:
                                    continue
                                if not first:
                                    first = chunk[:20]
                                tail = chunk[-20:] if len(chunk) >= 20 else (tail + chunk)[-20:]
                                out.write(chunk)
                                n += len(chunk)
                    last_req = time.time()
                    if not first.startswith(b'{"matches":') or not tail.rstrip().endswith(b"}"):
                        stop(f"the content for {date} does not look like a complete match json: "
                             f"starts with {first!r}, ends with {tail!r}")
                    err = None
                    break
                except requests.exceptions.RequestException as e:
                    last_req = time.time()
                    err = repr(e)
                    print(f"{date} network interruption (attempt {attempt+1}): {err}", flush=True)
                    time.sleep(30)
            if skipped:
                continue
            if err is not None:
                stop(f"{date}: 3 network interruptions in a row: {err}")
            final = part[:-5]
            os.replace(part, final)
            gz = os.path.getsize(final)
            total += n
            log([dt.datetime.now(UTC).isoformat(timespec="seconds"), g, date, ts, status,
                 n, gz, round(time.time() - t0, 1)])
            print(f"group {g} {date} {n/1e6:.1f} MB -> {gz/1e6:.1f} MB  {time.time()-t0:.0f}s  "
                  f"total {total/1024**3:.2f} GB", flush=True)
    print("Done, groups:", GROUPS, flush=True)


if __name__ == "__main__":
    main()
