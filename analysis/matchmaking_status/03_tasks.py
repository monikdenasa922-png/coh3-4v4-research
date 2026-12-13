# -*- coding: utf-8 -*-
"""Step 3: tasks 1-6 and 8 (before/after, hourly volume and regions, gap vs result, parties, cross-faction
ratings, rating changes, streaks and retention). One CSV is written per task; inside it the first column
`table` separates the sub-tables.
Data source: coh3stats.com open data

Usage (from the repository root):
  python analysis/matchmaking_status/03_tasks.py            all tasks
  python analysis/matchmaking_status/03_tasks.py 1 4 8      selected tasks only
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as C
from common import pr, flag, med, q, r1, r4

D = C.load()
N = D.N
BANDS = ["ALL"] + C.BAND_NAMES
V30 = D.start >= C.D_1105                      # the 3.0 period (by date)
P3 = D.start >= C.D_1113
LIVE_30 = C.D_1105 + 16 * 3600                 # 3.0 actually went live at about 16:00 UTC on 11-05 (the gaps change from this hour on)
LIVE_1113 = C.D_1113 + 18 * 3600               # the 11-13 adjustment: starting ratings change from 17:00-18:00 UTC on
LAST_DATE = C.date_of(D.data_end - 1)


def band_mask(b):
    return np.ones(N, bool) if b == "ALL" else (D.band == b)


# ====================================================================== task 1
def match_metrics(m):
    n = int(m.sum())
    row = {"n_matches": n}
    if n == 0:
        return row
    row["avg_gap_median"] = med(D.avg_gap[m])
    row["max_pos_gap_median"] = med(D.max_pos[m])
    row.update(pr("acceptable150", D.acc150[m].sum(), n))
    row.update(pr("acceptable100", D.acc100[m].sum(), n))
    row.update(pr("avg_gap_ge100", (D.avg_gap[m] >= 100).sum(), n))
    row["team_spread_median"] = med(D.spread_team[m].ravel())
    row["full_spread_median"] = med(D.spread_all[m])
    row["flag"] = flag(n)
    return row


def task1():
    rows = []
    periods = [(name, (D.start >= a) & (D.start < b)) for name, a, b in C.PERIODS]
    # Supplement: two segments cut at the moments the changes actually took effect (for comparison; they do not
    # replace the four periods above)
    periods.append(("S1_1105T16-1108_3.0_live_only", (D.start >= LIVE_30) & (D.start < C.D_1109)))
    periods.append(("S3_1113T18-%s_after_change_only" % LAST_DATE[5:].replace("-", ""), D.start >= LIVE_1113))
    for name, pm in periods:
        for b in BANDS:
            rows.append({"table": "by_period_band", "period": name, "band": b,
                         **match_metrics(pm & band_mask(b))})
    for day in np.unique(D.day):
        rows.append({"table": "by_day", "date_utc": C.date_of(day), "band": "ALL",
                     **match_metrics(D.day == day)})
    C.write_table(
        "task1_before_after.csv",
        "Before / after the adjustments. by_period_band: the four periods (P0-P3, by the UTC date of the match start) "
        "crossed with the rating bands; S1 and S3 are supplementary segments cut at the moments the changes actually took effect. "
        "by_day: one row per day. All gaps use pre-match ratings; team_spread counts each of the two teams of a match once; "
        "proportions come with Wilson 95%% intervals. "
        "P3 ends on %s (the last day in the downloaded data)." % LAST_DATE, rows)


# ====================================================================== task 2
def task2():
    rows = []
    m = P3
    ndays = len(np.unique(D.day[m]))
    country = D.country[m].reshape(-1, 8)
    region = D.region[m].reshape(-1, 8)
    hour = D.hour[m]
    cs, cc = np.unique(country, return_counts=True)
    top = list(cs[np.argsort(-cc)][:10])
    nreg = np.array([len(set(r)) for r in region])
    for h in list(range(24)) + ["ALL"]:
        hm = np.ones(len(hour), bool) if h == "ALL" else (hour == h)
        nm = int(hm.sum())
        row = {"table": "hourly_matches", "hour_utc": h, "n_matches": nm,
               "matches_per_day": r1(nm / ndays), "n_days": ndays}
        row.update(pr("single_region_match", (nreg[hm] == 1).sum(), nm))
        row["mean_distinct_regions"] = r4(nreg[hm].mean()) if nm else ""
        rows.append(row)
    for h in list(range(24)) + ["ALL"]:
        hm = np.ones(len(hour), bool) if h == "ALL" else (hour == h)
        c = country[hm].ravel()
        n = len(c)
        for name in top + ["other"]:
            k = int((~np.isin(c, top)).sum()) if name == "other" else int((c == name).sum())
            rows.append({"table": "hourly_country", "hour_utc": h, "country": name,
                         "n_player_slots": n, **pr("share", k, n)})
    for h in list(range(24)) + ["ALL"]:
        hm = np.ones(len(hour), bool) if h == "ALL" else (hour == h)
        rg = region[hm].ravel()
        n = len(rg)
        for rid, rname in C.REGION.items():
            rows.append({"table": "hourly_region", "hour_utc": h, "leaderboardregion_id": rid,
                         "region_name": rname, "n_player_slots": n, **pr("share", (rg == rid).sum(), n)})
    for kk in range(1, int(nreg.max()) + 1):
        rows.append({"table": "regions_per_match", "n_distinct_regions": kk,
                     "n_matches": len(nreg), **pr("share", (nreg == kk).sum(), len(nreg))})
    C.write_table(
        "task2_hourly_regions.csv",
        "11-13 to %s, by UTC hour (hour_utc=ALL is the whole day): hourly_matches is the number of matches; "
        "hourly_country is the share of player entries from each of the top 10 countries; "
        "hourly_region is the share of player entries for each leaderboardregion_id; "
        "regions_per_match is how many different regions the 8 players of a match come from. "
        "Region names are taken from coh3-data.ts in the coh3-stats repository." % LAST_DATE, rows)


# ====================================================================== task 3
GAP_BINS = [("<25", 0, 25), ("25-100", 25, 100), ("100-200", 100, 200), (">=200", 200, 1e9)]


def task3():
    rows = []
    hi_win = np.where(D.signed_avg > 0, D.allies_win, ~D.allies_win)
    tie = D.signed_avg == 0
    for b in BANDS:
        bm = V30 & band_mask(b)
        for name, a, z in GAP_BINS:
            m = bm & ~tie & (D.avg_gap >= a) & (D.avg_gap < z)
            n = int(m.sum())
            rows.append({"table": "higher_side_winrate", "band": b, "avg_gap_bin": name, "n_matches": n,
                         **pr("higher_side_win", hi_win[m].sum(), n), "flag": flag(n)})
        rows.append({"table": "higher_side_winrate", "band": b, "avg_gap_bin": "exact_tie_excluded",
                     "n_matches": int((bm & tie).sum())})
    for b in BANDS:
        m = V30 & band_mask(b)
        n = int(m.sum())
        X = np.column_stack([np.ones(n), D.d[m] / 100.0])
        y = D.allies_win[m].astype(float)
        try:
            beta, se = C.logit_fit(X, y)
        except np.linalg.LinAlgError:
            rows.append({"table": "logit_allies_win", "band": b, "n_matches": n, "flag": "fit_failed"})
            continue
        for i, term in enumerate(["intercept", "pos1", "pos2", "pos3", "pos4"]):
            row = {"table": "logit_allies_win", "band": b, "n_matches": n, "term": term,
                   "coef": r4(beta[i]), "se": r4(se[i]), "z": r4(beta[i] / se[i]),
                   "coef_lo95": r4(beta[i] - 1.96 * se[i]), "coef_hi95": r4(beta[i] + 1.96 * se[i]),
                   "flag": flag(n, 500)}
            rows.append(row)
    C.write_table(
        "task3_gap_and_result.csv",
        "11-05 to %s. higher_side_winrate: win rate of the side with the higher average rating, binned by average rating gap "
        "(matches in which the two teams have exactly the same average rating are not counted). "
        "logit_allies_win: logistic regression; the dependent variable is whether Allies won, the independent variables are "
        "the position gaps of ranks 1-4 (Allies minus Axis, per 100 points); "
        "coef is the log-odds coefficient." % LAST_DATE, rows)


# ====================================================================== task 4
def team_comp(size):
    """size[N,2,4] -> composition of each team [N,2]: solo / party2 / party2+2 / party3 / party4"""
    mx = size.max(2)
    n2 = (size == 2).sum(2)
    out = np.full(mx.shape, "solo", dtype=object)
    out[(mx == 2) & (n2 == 2)] = "party2"
    out[(mx == 2) & (n2 == 4)] = "party2+2"
    out[mx == 3] = "party3"
    out[mx == 4] = "party4"
    return out


COMPS = ["solo", "party2", "party2+2", "party3", "party4"]


def task4():
    rows = []
    win2 = np.stack([D.allies_win, ~D.allies_win], 1)                    # [N,2] whether this team won
    own_minus_opp = np.stack([D.signed_avg, -D.signed_avg], 1)           # [N,2] this team's average rating minus the opponents'
    for defn, size in (("loose_2plus_games_3h", D.party_size), ("strict_3plus_games_chain", D.party_size_strict)):
        comp = team_comp(size)
        has = comp != "solo"
        for b in BANDS:
            bm = V30 & band_mask(b)
            nt = int(bm.sum()) * 2
            c = comp[bm].ravel()
            for name in COMPS + ["any_party"]:
                k = (c != "solo").sum() if name == "any_party" else (c == name).sum()
                rows.append({"table": "team_composition", "definition": defn, "band": b, "composition": name,
                             "n_teams": nt, **pr("share", k, nt), "flag": flag(nt)})
            # share of player entries that are in a party
            sz = size[bm].ravel()
            for s in (2, 3, 4):
                rows.append({"table": "player_in_party_share", "definition": defn, "band": b, "party_size": s,
                             "n_player_slots": len(sz), **pr("share", (sz == s).sum(), len(sz))})
            nm = int(bm.sum())
            h = has[bm]
            types = {"party_vs_solo": h[:, 0] != h[:, 1], "party_vs_party": h[:, 0] & h[:, 1],
                     "solo_vs_solo": ~h[:, 0] & ~h[:, 1]}
            for name, tmk in types.items():
                rows.append({"table": "match_type", "definition": defn, "band": b, "match_type": name,
                             "n_matches": nm, **pr("share", tmk.sum(), nm), "flag": flag(nm)})
            # party vs solo (a team with a party against an all-solo team): rating gap and win rate of the party side
            pvs = bm & (has[:, 0] != has[:, 1])
            pside = np.where(has[:, 0], 0, 1)                            # which side the party is on
            idx = np.nonzero(pvs)[0]
            pcomp = comp[idx, pside[idx]]
            gap = own_minus_opp[idx, pside[idx]]
            pw = win2[idx, pside[idx]]
            for name in ["ALL"] + COMPS[1:]:
                sm = np.ones(len(idx), bool) if name == "ALL" else (pcomp == name)
                n = int(sm.sum())
                close = sm & (np.abs(gap) <= 25)
                row = {"table": "party_vs_solo", "definition": defn, "band": b, "party_side_composition": name,
                       "n_matches": n}
                if n:
                    row["party_minus_solo_avg_rating_mean"] = r1(gap[sm].mean())
                    row["party_minus_solo_avg_rating_median"] = med(gap[sm])
                    row.update(pr("party_side_win", pw[sm].sum(), n))
                    row["n_matches_gap_le25"] = int(close.sum())
                    row.update(pr("party_side_win_gap_le25", pw[close].sum(), close.sum()))
                row["flag"] = flag(min(n, int(close.sum())))
                rows.append(row)
    # Reference: share of opponent pairs that happen to be matched together again within 3 hours (members of a
    # party cannot be opponents of each other, so this is the level of "matchmaking coincidence")
    for b in BANDS:
        bm = V30 & band_mask(b)
        tc = D.team_chain[:, :, bm].ravel()
        oc = D.opp_chain[:, bm].ravel()
        rows.append({"table": "chance_repeat_baseline", "band": b,
                     "n_teammate_pairs": len(tc), **pr("teammate_2plus", (tc >= 2).sum(), len(tc)),
                     **pr("teammate_3plus", (tc >= 3).sum(), len(tc)),
                     "n_opponent_pairs": len(oc), **pr("opponent_2plus", (oc >= 2).sum(), len(oc)),
                     **pr("opponent_3plus", (oc >= 3).sum(), len(oc))})
    C.write_table(
        "task4_parties.csv",
        "Approximate party inference, 11-05 to %s (all 20 days were used for the inference). The data has no party marker, "
        "so there are two party definitions: loose = the same pair of players on the same team in 2 or more matches within 3 hours "
        "(the original definition; it also counts pairs that the matchmaker happened to put together repeatedly); "
        "strict = 3 or more matches in a row on the same team (it misses parties that played only 2 matches). "
        "chance_repeat_baseline gives the share of opponent pairs that meet repeatedly in the same way, to estimate the false positives. "
        "team_composition is counted per team; the rating band is by the average rating of the 8 players." % LAST_DATE,
        rows)


# ====================================================================== task 5
def task5():
    rows = []
    m = V30
    f = pd.DataFrame({"pid": D.pid[m].ravel(), "race": D.race[m].ravel(),
                      "new": np.maximum(D.new[m].ravel(), 0),          # the rating floor is 0; post-match ratings below 0 are counted as 0
                      "games": D.games[m].ravel(), "start": np.repeat(D.start[m], 8)})
    last = f.sort_values("start", kind="stable").groupby(["pid", "race"], sort=False).last().reset_index()
    for variant, sub in (("all_factions", last), ("factions_with_20plus_games", last[last.games >= 20])):
        g = sub.groupby("pid").new.agg(["count", "max", "min"])
        g = g[g["count"] >= 2]
        diff = (g["max"] - g["min"]).to_numpy()
        band = C.band_of(g["max"].to_numpy())
        for b in BANDS:
            x = diff if b == "ALL" else diff[band == b]
            n = len(x)
            rows.append({"table": "cross_faction_gap", "variant": variant, "band_of_highest_faction": b,
                         "n_players": n, "gap_median": med(x), "gap_p75": q(x, 75), "gap_p90": q(x, 90),
                         "gap_mean": r1(x.mean()) if n else "", **pr("gap_ge200", (x >= 200).sum(), n),
                         "flag": flag(n)})
        nf = sub.groupby("pid").size()
        for kk in (1, 2, 3, 4):
            rows.append({"table": "factions_played", "variant": variant, "n_factions": kk,
                         "n_players": len(nf), **pr("share", (nf == kk).sum(), len(nf))})
    C.write_table(
        "task5_cross_faction.csv",
        "Cross-faction ratings, 11-05 to %s. For each player and each faction the post-match rating of the last match is taken; "
        "for players who played two or more factions, the distribution of the gap between their highest and their lowest faction rating, "
        "split by the rating band of the highest rating. variant=factions_with_20plus_games only counts factions with at least "
        "20 matches played (ratings move a lot during the first 20 matches)." % LAST_DATE, rows)


# ====================================================================== task 6
GAME_BINS = [("1-5", 1, 5), ("6-10", 6, 10), ("11-20", 11, 20), ("21-50", 21, 50), ("51+", 51, 10 ** 9)]
GAP6 = [("<=-200", -1e9, -200), ("-200..-100", -200, -100), ("-100..-50", -100, -50), ("-50..-25", -50, -25),
        ("-25..0", -25, 0), ("0..25", 0, 25), ("25..50", 25, 50), ("50..100", 50, 100),
        ("100..200", 100, 200), (">200", 200, 1e9)]


def task6():
    rows = []
    win2 = np.stack([D.allies_win, ~D.allies_win], 1)
    own_minus_opp = np.stack([D.signed_avg, -D.signed_avg], 1)
    f = pd.DataFrame({"pid": D.pid.ravel(), "race": D.race.ravel(), "old": D.old.ravel(), "new": D.new.ravel(),
                      "games": D.games.ravel(), "start": np.repeat(D.start, 8),
                      "win": np.repeat(win2, 4, axis=1).ravel(),
                      "gap": np.repeat(own_minus_opp, 4, axis=1).ravel()})
    f["delta"] = f.new - f.old
    # --- pre-match rating of match 1 (the rating a new faction starts from)
    g1 = f[f.games == 1]
    sp = [("1029-1104_pre3.0", C.FIRST_DAY, C.D_1105), ("1105-1112", C.D_1105, C.D_1113),
          ("1113_00h-18h_transition", C.D_1113, LIVE_1113), ("1113_18h-%s" % LAST_DATE[5:].replace("-", ""), LIVE_1113, 2e9)]
    for name, a, b in sp:
        x = g1[(g1.start >= a) & (g1.start < b)].old.to_numpy()
        n = len(x)
        row = {"table": "first_game_start_rating", "period": name, "n_first_games": n,
               "mean": r1(x.mean()), "p10": q(x, 10), "p25": q(x, 25), "median": med(x), "p75": q(x, 75), "p90": q(x, 90)}
        row.update(pr("eq_600", (x == 600).sum(), n))
        row.update(pr("btw_601_799", ((x > 600) & (x < 800)).sum(), n))
        row.update(pr("eq_800", (x == 800).sum(), n))
        row.update(pr("btw_801_999", ((x > 800) & (x < 1000)).sum(), n))
        row.update(pr("eq_1000", (x == 1000).sum(), n))
        row["n_other_values"] = int(n - ((x >= 600) & (x <= 1000)).sum())
        rows.append(row)
    # --- check of the starting-rating rule: starting rating = base + points per match x matches played before (capped at 1000)
    fs = f.sort_values("start", kind="stable")
    for name, a, b, base, step in (("before_1113_17h", C.FIRST_DAY, C.D_1113 + 17 * 3600, 800, 10),
                                   ("after_1113_18h", LIVE_1113, 2e9, 600, 20)):
        t = g1[(g1.start >= a) & (g1.start < b)][["pid", "race", "start", "old"]]
        t = t.rename(columns={"race": "nrace", "start": "nstart", "old": "nold"})
        prev = fs.merge(t, on="pid")
        prev = prev[(prev.start < prev.nstart) & (prev.race != prev.nrace)]
        lastg = prev.groupby(["pid", "nrace", "nold", "race"], sort=False).games.last().reset_index()
        tot = lastg.groupby(["pid", "nrace", "nold"]).games.sum().reset_index()
        pred = np.minimum(1000, base + step * tot.games.to_numpy())
        act = tot.nold.to_numpy()
        n = len(tot)
        rows.append({"table": "start_rating_rule_check", "period": name, "base": base, "step_per_prior_game": step,
                     "cap": 1000, "n_first_games_no_prior_match_in_data": int(len(t) - n),
                     "n_first_games_with_other_faction_seen": n,
                     **pr("actual_eq_predicted", (act == pred).sum(), n),
                     **pr("actual_ge_predicted", (act >= pred).sum(), n)})
    # --- absolute rating change per match, by number of matches played
    per2 = [("1029-1104_pre3.0", f.start < C.D_1105), ("1105-%s_v3.0" % LAST_DATE[5:].replace("-", ""), f.start >= C.D_1105)]
    for pname, pm in per2:
        for res, rm in (("all", np.ones(len(f), bool)), ("win", f.win.to_numpy()), ("loss", ~f.win.to_numpy())):
            for bname, a, b in GAME_BINS:
                x = f.delta[pm & rm & (f.games >= a) & (f.games <= b)].abs().to_numpy()
                n = len(x)
                rows.append({"table": "abs_change_by_games_played", "period": pname, "result": res,
                             "game_number_bin": bname, "n_player_games": n,
                             "abs_change_mean": r4(x.mean()) if n else "", "abs_change_median": med(x),
                             "abs_change_p10": q(x, 10), "abs_change_p90": q(x, 90), "flag": flag(n)})
    # --- rating gain / loss by pre-match average rating gap (this team's average rating minus the opponents')
    for pname, pm in per2:
        for exp, em in (("all", np.ones(len(f), bool)), ("game_number_51plus", (f.games > 50).to_numpy())):
            for res, rm in (("win", f.win.to_numpy()), ("loss", ~f.win.to_numpy())):
                for bname, a, b in GAP6:
                    x = f.delta[pm & em & rm & (f.gap > a) & (f.gap <= b)].to_numpy()
                    n = len(x)
                    rows.append({"table": "change_by_pre_match_gap", "period": pname, "experience": exp,
                                 "result": res, "own_minus_opp_avg_bin": bname, "n_player_games": n,
                                 "change_mean": r4(x.mean()) if n else "", "change_median": med(x),
                                 "change_p10": q(x, 10), "change_p90": q(x, 90), "flag": flag(n)})
    C.write_table(
        "task6_rating_changes.csv",
        "How ratings go up and down, all 20 days. game number = wins + losses (both are post-match counts, so match 1 is wins + losses = 1). "
        "first_game_start_rating: pre-match rating of match 1; "
        "start_rating_rule_check: check of \"starting rating = base + points per match x matches played before\"; "
        "abs_change_by_games_played: |post-match rating - pre-match rating| by number of matches played; "
        "change_by_pre_match_gap: rating change by pre-match average rating gap (this team minus the opponents; bins are open on the left "
        "and closed on the right).",
        rows)


# ====================================================================== task 8
def local_day_offsets(country, region, start):
    """Day boundary for each country: the time of day with the fewest matches for that country (the centre hour, in
    UTC, of the lowest point of a 5-hour sliding window).
    Countries with fewer than 3000 player entries use the boundary of their region. Returns the offset in seconds
    for each row and an explanatory table"""
    hour = (start % 86400) // 3600
    off = np.zeros(len(start), np.int64)
    info = []

    def trough(mask):
        h = np.bincount(hour[mask], minlength=24).astype(float)
        sm = sum(np.roll(h, k) for k in (-2, -1, 0, 1, 2))
        return int(np.argmin(sm))
    reg_tr = {}
    for rid in np.unique(region):
        reg_tr[int(rid)] = trough(region == rid)
        off[region == rid] = reg_tr[int(rid)] * 3600
    cs, cc = np.unique(country, return_counts=True)
    for c, n in zip(cs, cc):
        if n >= 3000:
            mk = country == c
            t = trough(mk)
            off[mk] = t * 3600
            info.append({"table": "local_day_boundary", "country": c, "n_player_games": int(n),
                         "day_starts_at_hour_utc": t})
    for rid, t in reg_tr.items():
        info.append({"table": "local_day_boundary", "country": "(other countries in region)",
                     "leaderboardregion_id": rid, "day_starts_at_hour_utc": t})
    return off, info


STREAK_GROUPS = [("1", 1, 1), ("2", 2, 2), ("3", 3, 3), ("4+", 4, 10 ** 6), ("any", 1, 10 ** 6)]


def streak_rows(F, data_end, label, outcomes=("again_60min", "again_same_day", "back_next_day")):
    """F: one row per player per match, already containing off (the offset of the local day boundary). Returns the result rows"""
    F = F.sort_values(["pid", "start", "end"], kind="stable").reset_index(drop=True)
    pid = F.pid.to_numpy(); start = F.start.to_numpy(); end = F.end.to_numpy()
    win = F.win.to_numpy(); off = F.off.to_numpy()
    n = len(F)
    idx = np.arange(n)
    first = np.r_[True, pid[1:] != pid[:-1]]
    last = np.r_[pid[1:] != pid[:-1], True]
    prev_end = np.r_[0, end[:-1]]
    new_sess = first | (start - prev_end > 3600)        # more than 60 minutes after the end of the previous match starts a new session
    chg = first | np.r_[True, win[1:] != win[:-1]]

    def run_len(brk):
        rs = np.maximum.accumulate(np.where(brk, idx, 0))
        return idx - rs + 1
    streak_w = run_len(chg | new_sess)                  # counted within the session only
    streak_a = run_len(chg)                             # counted on across sessions
    runs_in_pid = np.cumsum(chg) - np.maximum.accumulate(np.where(first, np.cumsum(chg), 0))
    exact_a = runs_in_pid > 0                           # the win / loss streak length is exact only once the player has had a win-loss switch in the data

    next_start = np.r_[start[1:], 0]
    has_next = ~last
    res = {
        "again_60min": (has_next & (next_start - end <= 3600), end + 3600 <= data_end),
    }
    day = (start - off) // 86400
    next_day = np.r_[day[1:], -1]
    res["again_same_day"] = (has_next & (next_day == day), (day + 1) * 86400 + off <= data_end)
    key = pid * 100000 + day
    res["back_next_day"] = (np.isin(key + 1, np.unique(key)), (day + 2) * 86400 + off <= data_end)

    pband = C.band_of(F.old.to_numpy())
    unf_avg = F.team_diff.to_numpy() <= -100
    unf_pos = F.min_pos.to_numpy() <= -150
    rows = []
    for scope, st, ok in (("within_session", streak_w, np.ones(n, bool)), ("across_sessions", streak_a, exact_a)):
        for b in BANDS:
            bm = ok & (np.ones(n, bool) if b == "ALL" else (pband == b))
            for resname, rmask in (("loss", ~win), ("win", win)):
                for gname, lo, hi in STREAK_GROUPS:
                    gm = bm & rmask & (st >= lo) & (st <= hi)
                    if resname == "loss":
                        cats = [("all", np.ones(n, bool)), ("team_avg_lower_by_100plus", unf_avg),
                                ("some_position_lower_by_150plus", unf_pos), ("neither", ~unf_avg & ~unf_pos)]
                    else:
                        cats = [("all", np.ones(n, bool))]
                    for cname, cm in cats:
                        m = gm & cm
                        row = {"table": "streak_retention", "data": label, "streak_counted": scope,
                               "player_band": b, "last_result": resname, "streak_length": gname,
                               "last_match_unfavorable": cname}
                        ns = []
                        for o in outcomes:
                            val, elig = res[o]
                            mm = m & elig
                            nn = int(mm.sum())
                            ns.append(nn)
                            row[f"{o}_n"] = nn
                            row.update(pr(o, val[mm].sum(), nn))
                        row["flag"] = flag(min(ns))
                        rows.append(row)
    return rows


def task8():
    win2 = np.stack([D.allies_win, ~D.allies_win], 1)
    own_minus_opp = np.stack([D.signed_avg, -D.signed_avg], 1)
    pos_diff = D.old - D.old[:, ::-1, :]                              # this team's rank k minus the opponents' rank k
    min_pos = pos_diff.min(2)
    F = pd.DataFrame({"pid": D.pid.ravel(), "start": np.repeat(D.start, 8), "end": np.repeat(D.end, 8),
                      "win": np.repeat(win2, 4, axis=1).ravel(), "old": D.old.ravel(),
                      "team_diff": np.repeat(own_minus_opp, 4, axis=1).ravel(),
                      "min_pos": np.repeat(min_pos, 4, axis=1).ravel(),
                      "country": D.country.ravel(), "region": D.region.ravel()})
    off, info = local_day_offsets(F.country.to_numpy(), F.region.to_numpy(), F.start.to_numpy())
    F["off"] = off
    rows = streak_rows(F, D.data_end, "all_days_1029-%s" % LAST_DATE[5:].replace("-", ""))
    rows += streak_rows(F[F.start >= C.D_1105], D.data_end, "v3.0_1105-%s" % LAST_DATE[5:].replace("-", ""))
    # Check: 11-17 only (to compare with the earlier single-day figures; only the 60-minute outcome is meaningful)
    one = F[(F.start >= C.D_1117) & (F.start < C.D_1117 + 86400)]
    rows += streak_rows(one, C.D_1117 + 86400, "check_1117_only", outcomes=("again_60min",))
    rows += info
    C.write_table(
        "task8_streak_retention.csv",
        "Whether players keep playing after a loss / win streak. Each player's 4v4 matches are sorted by time (all factions together); "
        "more than 60 minutes after the end of the previous match starts a new session. "
        "again_60min = another match started within 60 minutes after this match ended; again_same_day = played again on the same day; "
        "back_next_day = has a match on the next day. "
        "A \"day\" is cut at the activity trough of the player's country (see local_day_boundary). "
        "streak_counted: within_session counts the loss streak within the session only, "
        "across_sessions counts it on across sessions. Each proportion only counts matches whose follow-up time window lies entirely "
        "within the data range (_n is the number of such matches).", rows)


TASKS = {"1": task1, "2": task2, "3": task3, "4": task4, "5": task5, "6": task6, "8": task8}
if __name__ == "__main__":
    for t in (sys.argv[1:] or list(TASKS)):
        TASKS[t]()
