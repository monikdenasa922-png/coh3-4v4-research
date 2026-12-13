# -*- coding: utf-8 -*-
"""Queue and match search: given the units currently in queue, return the matches to start.

Procedure (call tick once every TICK_S seconds):
1. Starting from the unit that has waited longest, each unit in turn acts as the "anchor" and we try to
   build a match around it.
2. Candidates: for each member rating of the anchor, take the closest few solos and parties on the anchor's
   own side and on the opposing side (see POOL_* in params).
3. Combine the candidates into every own team and every opposing team that has exactly 4 players without
   splitting a party, pair them all, check each pairing against the rules in core, and among the qualified
   pairings pick the one with the lowest cost (ties broken at random).
4. Units of a started match leave the queue; the "carried" flags are updated from that match and affect later
   searches.
Wide parties share the queue with all other units; their members simply take part with "own rating + per-size
boost" (core.mm_ratings).

This module only decides *which combinations are searched* (the search scope). All rules live in core.py.
Every selected match is re-checked once more with core.evaluate().

Optimisation (does not change results): when a unit fails to find a match we remember the current
"queue state number". While the queue is unchanged (nobody joined or left, no unit's cap or same-structure
window changed) the unit is not retried, because the result would still be a failure.
"""
import itertools
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from . import core
from .core import Unit
from .params import Params, DEFAULT


@dataclass
class Match:
    t: float                         # match start time
    allies: List[Unit]
    axis: List[Unit]
    allies_pids: Tuple[int, ...]     # by rank
    axis_pids: Tuple[int, ...]
    allies_ratings: np.ndarray       # by rank, matchmaking ratings
    axis_ratings: np.ndarray
    d: np.ndarray                    # position gaps, Allies - Axis
    cost: int
    lanes: Tuple[int, ...]           # lane of rank i
    lane_of_player: Dict[int, int]
    carried: Dict[int, bool]         # whether each player was carried in this match
    unit_cap: Dict[int, int]         # each unit's cap at match start
    wide: bool                       # the match contains a wide party (rating changes are halved)
    allies_true: np.ndarray          # by rank, true ratings
    axis_true: np.ndarray
    d_true: np.ndarray               # true-rating position gaps, Allies - Axis
    allies_wide: np.ndarray          # by rank, whether the player is a wide-party member
    axis_wide: np.ndarray


_COMBO_CACHE: Dict[Tuple[int, int], np.ndarray] = {}


def _combos(n: int, r: int) -> np.ndarray:
    """All combinations of r out of 0..n-1 (cached)."""
    key = (n, r)
    if key not in _COMBO_CACHE:
        _COMBO_CACHE[key] = np.array(list(itertools.combinations(range(n), r)), dtype=np.int64).reshape(-1, r)
    return _COMBO_CACHE[key]


def _fill_combos(cands: Sequence[int], sizes: Sequence[int], seats: int, max_units: int) -> np.ndarray:
    """Pick candidate units whose sizes add up to exactly `seats`; parties are never split.
    Returns an array [combinations, 4] of unit indices, padded with -1 when fewer than 4 units are used."""
    cands = np.asarray(cands, dtype=np.int64)
    sizes = np.asarray(sizes, dtype=np.int64)
    out = []
    for r in range(1, min(max_units, len(cands)) + 1):
        c = _combos(len(cands), r)
        c = c[sizes[c].sum(axis=1) == seats]
        if len(c):
            pad = np.full((len(c), 4), -1, np.int64)
            pad[:, :r] = cands[c]
            out.append(pad)
    return np.concatenate(out) if out else np.empty((0, 4), np.int64)


class Matchmaker:
    def __init__(self, p: Params = DEFAULT, seed: int = 0, region_lock: bool = False,
                 family_share: Optional[Dict[int, int]] = None):
        self.p = p
        self.rng = np.random.default_rng(seed)
        self.region_lock = region_lock           # True = only match players of the same region
        self.main_of = dict(family_share or {})  # family sharing: account -> main account; one main account's accounts never share a match
        self.units: Dict[int, Unit] = {}
        self.carried_last: Dict[int, bool] = {}  # whether each player was carried in their last match
        self._epoch = 0
        self._last_fail: Dict[int, int] = {}
        self._phase: Dict[int, Tuple[int, bool]] = {}

    # ------------------------------------------------------------ joining / leaving the queue
    def add(self, unit: Unit):
        self.units[unit.uid] = unit
        self._epoch += 1

    def cancel(self, uid: int):
        if self.units.pop(uid, None) is not None:
            self._epoch += 1
        self._last_fail.pop(uid, None)
        self._phase.pop(uid, None)

    # ------------------------------------------------------------ one search pass
    def tick(self, now: float) -> List[Match]:
        if not self.units:
            return []
        p = self.p
        us = sorted(self.units.values(), key=lambda u: (u.enqueue_t, u.uid))
        n = len(us)
        R = np.full((n, 4), np.nan)                 # matchmaking ratings (wide-party members boosted)
        T = np.full((n, 4), np.nan)                 # true ratings
        for i, u in enumerate(us):
            R[i, :u.size] = core.mm_ratings(u, p)
            T[i, :u.size] = u.ratings
        size = np.array([u.size for u in us])
        wait = now - np.array([u.enqueue_t for u in us], dtype=float)
        high = np.array([core.is_high_unit(u.ratings, p) for u in us])
        cap = core.relax_cap(wait, np.array([u.opted_in for u in us]), p, high)
        mir = core.mirror_active(size, wait, p, high)
        changed = False
        for i, u in enumerate(us):
            ph = (int(cap[i]), bool(mir[i]))
            if self._phase.get(u.uid) != ph:
                self._phase[u.uid] = ph
                changed = True
        if changed:
            self._epoch += 1
        S = dict(
            us=us, R=R, T=T, tsum=np.nansum(T, axis=1), size=size, cap=cap, mir=mir,
            side=np.array([u.side for u in us]),
            region=np.array([u.region for u in us]),
            wide=np.array([core.is_wide_party(u.ratings, p) for u in us]),
            mean=np.nanmean(R, axis=1),
            code=5 ** (size - 1),                                  # the unit's term in composition_code
            taken=np.zeros(n, bool))
        out = []
        S["prot"] = np.array([any(self.carried_last.get(q, False) for q in u.pids) for u in us])
        for a in range(n):
            if S["taken"][a]:
                continue
            uid = us[a].uid
            if self._last_fail.get(uid) == self._epoch:
                continue
            m = self._attempt(a, S, now)
            if m is None:
                self._last_fail[uid] = self._epoch
                continue
            out.append(m)
            ids = {u.uid for u in m.allies + m.axis}
            for i, u in enumerate(us):
                if u.uid in ids:
                    S["taken"][i] = True
            self.carried_last.update(m.carried)
            S["prot"] = np.array([any(self.carried_last.get(q, False) for q in u.pids) for u in us])
            self._epoch += 1
        for m in out:
            for u in m.allies + m.axis:
                self.units.pop(u.uid, None)
                self._last_fail.pop(u.uid, None)
                self._phase.pop(u.uid, None)
        return out

    # ------------------------------------------------------------ candidates
    def _pool(self, mask, refs, k_solo, S):
        """Candidates within mask:
        - solos: the closest few to each reference rating (the more references, the fewer per reference;
          about k_solo or more in total);
        - parties: by distance between the party's mean and the mean of the references, POOL_PARTY each of
          normal and wide parties of every size (2, 3, 4).
        All ratings are matchmaking ratings (wide-party members boosted)."""
        idx = np.nonzero(mask)[0]
        if len(idx) == 0:
            return []
        size = S["size"][idx]
        wide = S["wide"][idx]
        refs = np.asarray(refs, float)
        pick = set()
        si = np.nonzero(size == 1)[0]
        if len(si):
            k = -(-k_solo // len(refs)) + (1 if len(refs) > 1 else 0)
            r1 = S["R"][idx[si], 0]
            for x in refs:
                pick.update(idx[si[np.argsort(np.abs(r1 - x), kind="stable")[:k]]].tolist())
        dm = np.abs(S["mean"][idx] - refs.mean())
        for s in (2, 3, 4):
            for wflag in (False, True):
                gi = np.nonzero((size == s) & (wide == wflag))[0]
                if len(gi):
                    pick.update(idx[gi[np.argsort(dm[gi], kind="stable")[:self.p.POOL_PARTY]]].tolist())
        return sorted(pick)

    def _teams(self, options, S):
        """Turn groups of units ([combinations, 4] unit indices, -1 = empty) into teams; return arrays sorted by rank."""
        O = len(options)
        valid = options >= 0
        o = np.where(valid, options, 0)
        R = np.where(valid[:, :, None], S["R"][o], np.nan).reshape(O, 16)            # at most 4 players per unit
        C = np.broadcast_to(S["cap"][o][:, :, None], (O, 4, 4)).reshape(O, 16)
        key = np.where(np.isnan(R), -np.inf, R)
        order = np.argsort(-key, axis=1, kind="stable")[:, :4]                       # the 4 real players, high to low
        r = np.take_along_axis(R, order, axis=1)
        c = np.take_along_axis(C, order, axis=1)
        prot = (S["prot"][o] & valid).any(axis=1)                                    # someone on the team was carried last match
        prot_nw = (S["prot"][o] & ~S["wide"][o] & valid).any(axis=1)                  # ... and is not a wide-party member
        has_wide = (S["wide"][o] & valid).any(axis=1)
        tsum = np.where(valid, S["tsum"][o], 0).sum(axis=1)                          # sum of true ratings
        comp = np.where(valid, S["code"][o], 0).sum(axis=1)                          # core.composition_code
        mir = (S["mir"][o] & valid).any(axis=1)
        return dict(r=r, c=c, prot=prot, prot_nw=prot_nw, has_wide=has_wide, tsum=tsum, comp=comp, mir=mir)

    # ------------------------------------------------------------ build a match around anchor a
    def _attempt(self, a, S, now) -> Optional[Match]:
        p = self.p
        avail = ~S["taken"]
        avail[a] = False
        if self.region_lock:
            avail &= S["region"] == S["region"][a]
        own = avail & (S["side"] == S["side"][a])
        opp = avail & (S["side"] != S["side"][a])
        sa = int(S["size"][a])
        if S["size"][own].sum() + sa < 4 or S["size"][opp].sum() < 4:
            return None
        refs = S["R"][a, :sa]
        own_pool = self._pool(own, refs, p.POOL_OWN, S) if sa < 4 else []
        opp_pool = self._pool(opp, refs, p.POOL_OPP, S)
        if sa < 4:
            fill = _fill_combos(own_pool, S["size"][own_pool], 4 - sa, 3)
            own_opts = np.concatenate([np.full((len(fill), 1), a), fill[:, :3]], axis=1)
        else:
            own_opts = np.array([[a, -1, -1, -1]])
        opp_opts = _fill_combos(opp_pool, S["size"][opp_pool], 4, 4)
        if not len(own_opts) or not len(opp_opts):
            return None
        A = self._teams(own_opts, S)
        B = self._teams(opp_opts, S)
        # ---- all rules (core) for every combination at once: [own options, opposing options]
        d = core.position_diffs(A["r"][:, None, :], B["r"][None, :, :])
        lim = core.position_limits(A["c"][:, None, :], B["c"][None, :, :], p)
        ts = A["tsum"][:, None] - B["tsum"][None, :]                                 # true-rating sum difference seen from own side
        ok = core.is_qualified(d, lim, False, p)
        ok &= core.protection_ok(d, A["prot"][:, None] | B["prot"][None, :], A["prot_nw"][:, None],
                                 A["has_wide"][:, None], ts, p)
        ok &= core.protection_ok(d, False, B["prot_nw"][None, :], B["has_wide"][None, :], -ts, p)
        ok &= core.structure_ok(A["comp"][:, None], B["comp"][None, :], A["mir"][:, None], B["mir"][None, :])
        if not ok.any():
            return None
        cost = np.where(ok, core.match_cost(d), np.inf)
        while True:
            best = cost.min()
            if not np.isfinite(best):
                return None
            ties = np.argwhere(cost == best)
            i, j = ties[int(self.rng.integers(len(ties)))] if len(ties) > 1 else ties[0]
            allp = [self.main_of.get(q, q) for x in list(own_opts[i]) + list(opp_opts[j]) if x >= 0
                    for q in S["us"][x].pids]
            if len(set(allp)) == 8:                 # one player (or two family-sharing accounts of one main) may not appear twice
                break
            cost[i, j] = np.inf
        own_units = [S["us"][x] for x in own_opts[i] if x >= 0]
        opp_units = [S["us"][x] for x in opp_opts[j] if x >= 0]
        return self._make_match(own_units, opp_units, S["side"][a], now)

    def _make_match(self, own_units, opp_units, own_side, now) -> Match:
        allies, axis = (own_units, opp_units) if own_side == core.ALLIES else (opp_units, own_units)
        ev = core.evaluate(allies, axis, now, self.carried_last, self.p, self.rng, self.main_of)
        assert ev.qualified, ev.reasons                  # re-check: must agree with the single-match rules
        va = core.team_view(allies, now, self.carried_last, self.p)
        vx = core.team_view(axis, now, self.carried_last, self.p)
        carried = {}
        lane_of = {}
        for k in range(4):
            carried[va.pids[k]] = bool(ev.carried_a[k])
            carried[vx.pids[k]] = bool(ev.carried_b[k])
            lane_of[va.pids[k]] = ev.lanes[k]
            lane_of[vx.pids[k]] = ev.lanes[k]
        caps = {u.uid: int(core.unit_relax_cap(u, now, self.p)) for u in allies + axis}
        return Match(t=now, allies=list(allies), axis=list(axis), allies_pids=va.pids, axis_pids=vx.pids,
                     allies_ratings=va.ratings, axis_ratings=vx.ratings, d=ev.d, cost=ev.cost,
                     lanes=ev.lanes, lane_of_player=lane_of, carried=carried, unit_cap=caps,
                     wide=va.has_wide or vx.has_wide, allies_true=va.true_ratings, axis_true=vx.true_ratings,
                     d_true=ev.d_true, allies_wide=va.is_wide, axis_wide=vx.is_wide)
