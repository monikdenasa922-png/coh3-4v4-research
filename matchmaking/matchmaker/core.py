# -*- coding: utf-8 -*-
"""Scoring, lane split, relaxation, party and protection rules. All functions are pure and keep no state.

Most functions work on one match or on many at once: the last axis of a rating array is the 4 rank
slots, and any number of leading axes is allowed (queue.py uses this to compare thousands of
combinations in one call). For the single-match entry point see evaluate().

Terms:
- Unit: the smallest queueing entity, 1 player (solo) or a 2-4 player party. A party is never split.
- Rank: the 4 players of a team sorted by rating from high to low, ranks 1-4 (indices 0-3 in code).
- Position gap d_i = team A's rank-i rating - team B's rank-i rating.
- Matchmaking rating: for members of a wide party it is "true rating + per-size boost", for everyone
  else it is the true rating (wide_boost, mm_ratings). Ranking, position gaps, qualification and cost
  all use the matchmaking rating; "wide-party teammate carried" is judged on true ratings.
"""
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

from .params import Params, DEFAULT

ALLIES, AXIS = 0, 1


# =====================================================================
# Units
# =====================================================================
@dataclass
class Unit:
    """One queueing unit. ratings and pids correspond one-to-one; their order does not matter."""
    uid: int
    side: int                      # 0 = Allies, 1 = Axis (determined by the chosen faction)
    ratings: Tuple[int, ...]       # each player's rating for the faction chosen this match: solo rating for solos, team rating for parties
    pids: Tuple[int, ...]          # player ids (the main account under family sharing)
    enqueue_t: float               # time the unit entered the queue (seconds)
    opted_in: bool = False         # whether the unit accepts relaxation when asked; for a party the leader decides
    region: int = 0

    @property
    def size(self) -> int:
        return len(self.ratings)

    def spread(self) -> int:
        return max(self.ratings) - min(self.ratings)


def is_wide_party(ratings: Sequence[int], p: Params = DEFAULT) -> bool:
    """Wide party: 2+ players whose highest minus lowest true rating exceeds PARTY_SPREAD_LIMIT."""
    return len(ratings) >= 2 and max(ratings) - min(ratings) > p.PARTY_SPREAD_LIMIT


def wide_boost(ratings: Sequence[int], p: Params = DEFAULT) -> int:
    """Points added to each member of this unit for matchmaking: WIDE_MM_BOOST[size - 2] for a wide party, 0 otherwise."""
    if is_wide_party(ratings, p):
        return p.WIDE_MM_BOOST[len(ratings) - 2]
    return 0


def mm_ratings(unit: "Unit", p: Params = DEFAULT) -> Tuple[int, ...]:
    """Matchmaking ratings: wide-party members get wide_boost added, all other units use their true ratings.
    Ranking, position gaps and qualification (including the 150-point rule) all use these."""
    b = wide_boost(unit.ratings, p)
    return tuple(r + b for r in unit.ratings)


# =====================================================================
# Relaxation
# =====================================================================
def _schedule_cap(w, opted, ask_min, steps, every_min, step, pos_cap):
    """Cap under one schedule (w is an array of waiting seconds)."""
    cap = np.full(w.shape, pos_cap, dtype=np.int64)
    for minute, c in steps:
        cap = np.where(w >= minute * 60.0, c, cap)
    last_min, last_cap = steps[-1]
    extra = np.floor((w - last_min * 60.0) / (every_min * 60.0))
    cap = np.where(w >= last_min * 60.0, last_cap + extra.astype(np.int64) * step, cap)
    return np.where(np.asarray(opted, dtype=bool) & (w >= ask_min * 60.0), cap, pos_cap)


def is_high_unit(ratings: Sequence[int], p: Params = DEFAULT) -> bool:
    """High-tier unit: HIGH_TIER_RATING is enabled and some member's true rating is >= it."""
    return p.HIGH_TIER_RATING is not None and max(ratings) >= p.HIGH_TIER_RATING


def relax_cap(wait_s, opted_in, p: Params = DEFAULT, high=False):
    """The unit's current maximum position gap. wait_s, opted_in and high may be scalars or arrays.

    - Before ASK_AT_MIN minutes in queue: POS_CAP.
    - At ASK_AT_MIN the unit is asked once; a unit that declines stays at POS_CAP forever.
    - A unit that opts in relaxes on RELAX_STEPS (5 min 200, 7.5 min 250, 10 min 300 in the strict preset),
      then adds RELAX_AFTER_STEP every RELAX_AFTER_EVERY_MIN minutes, with no upper limit.
    - high = high-tier unit (is_high_unit): uses the HIGH_ASK_AT_MIN / HIGH_RELAX_STEPS / ... schedule instead.
    """
    w = np.asarray(wait_s, dtype=float)
    cap = _schedule_cap(w, opted_in, p.ASK_AT_MIN, p.RELAX_STEPS, p.RELAX_AFTER_EVERY_MIN,
                        p.RELAX_AFTER_STEP, p.POS_CAP)
    h = np.asarray(high, dtype=bool)
    if p.HIGH_TIER_RATING is not None and h.any():
        hc = _schedule_cap(w, opted_in, p.HIGH_ASK_AT_MIN, p.HIGH_RELAX_STEPS, p.HIGH_RELAX_AFTER_EVERY_MIN,
                           p.HIGH_RELAX_AFTER_STEP, p.POS_CAP)
        cap = np.where(h, hc, cap)
    return int(cap) if np.ndim(cap) == 0 else cap


def unit_relax_cap(unit: "Unit", now: float, p: Params = DEFAULT) -> int:
    """This unit's cap right now (the whole party shares one cap; high tier is decided per unit)."""
    return relax_cap(now - unit.enqueue_t, unit.opted_in, p, is_high_unit(unit.ratings, p))


# =====================================================================
# Scoring a match
# =====================================================================
def rank_team(ratings, *others):
    """Sort a team of 4 into ranks 1-4 by rating, high to low. others are arrays reordered the same way (e.g. caps)."""
    r = np.asarray(ratings)
    order = np.argsort(-r, axis=-1, kind="stable")
    out = [np.take_along_axis(r, order, axis=-1)]
    for o in others:
        out.append(np.take_along_axis(np.asarray(o), order, axis=-1))
    return out[0] if not others else tuple(out)


def position_diffs(a_ranked, b_ranked):
    """Position gaps d_i = team A rank i - team B rank i (both teams already sorted high to low)."""
    return np.asarray(a_ranked) - np.asarray(b_ranked)


def position_limits(cap_a_ranked, cap_b_ranked, p: Params = DEFAULT):
    """Maximum allowed gap at each position. cap_* are the current caps of the two players at that position
    (POS_CAP for a player who is not relaxed).

    RELAX_NEEDS_BOTH=False (default preset): a position may exceed POS_CAP if at least one of the two has
    relaxed; the limit is the higher of the two caps.
    RELAX_NEEDS_BOTH=True (strict preset): both must have relaxed; the limit is the lower of the two caps.
    """
    a = np.asarray(cap_a_ranked)
    b = np.asarray(cap_b_ranked)
    return np.minimum(a, b) if p.RELAX_NEEDS_BOTH else np.maximum(a, b)


def is_qualified(d, limits, protected=False, p: Params = DEFAULT):
    """Qualified: every |d_i| is within the limit for that position.
    In addition, if the match contains any player who was carried last match (protected),
    no position may exceed POS_CAP."""
    ad = np.abs(np.asarray(d))
    ok = (ad <= np.asarray(limits)).all(axis=-1)
    within_base = (ad <= p.POS_CAP).all(axis=-1)
    return ok & (~np.asarray(protected, dtype=bool) | within_base)


def match_cost(d):
    """Cost (lower is better) = sum|d_i| + |sum d_i|. Large gaps are not squared."""
    d = np.asarray(d)
    return np.abs(d).sum(axis=-1) + np.abs(d.sum(axis=-1))


# =====================================================================
# Lane split
# =====================================================================
LANE_SPLITS = (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2)))
"""The three ways to split 4 ranks into two lanes of two ranks each (index 0 = rank 1)."""


def split_lanes(d, rng: Optional[np.random.Generator] = None):
    """Players of the same rank share a lane. Among the three splits, choose the one that minimises the larger of
    the two lanes' |d_a + d_b|; ties are broken at random.

    Returns a tuple of length 4: the lane (0 or 1) of rank i; the lane containing rank 1 is lane 0.
    """
    d = np.asarray(d)
    scores = [max(abs(d[a] + d[b]), abs(d[c] + d[e])) for (a, b), (c, e) in LANE_SPLITS]
    best = min(scores)
    ties = [i for i, s in enumerate(scores) if s == best]
    pick = ties[0] if len(ties) == 1 else (ties[int(rng.integers(len(ties)))] if rng is not None else ties[0])
    lane = [0, 0, 0, 0]
    for r in LANE_SPLITS[pick][1]:
        lane[r] = 1
    return tuple(lane)


# =====================================================================
# Protection: "carried"
# =====================================================================
def carried_flags(d, p: Params = DEFAULT):
    """Which players were "carried" into this match. Returns boolean arrays (team A, team B), by rank.

    Carried = the player's own position gap is within POS_CAP, but some position in the match exceeds POS_CAP,
    and the player's team has a negative sum d_i (the team is at a disadvantage).
    d is from team A's point of view (A - B); team B sees -d.
    """
    d = np.asarray(d)
    ad = np.abs(d)
    some_over = (ad > p.POS_CAP).any(axis=-1, keepdims=True)
    own_ok = ad <= p.POS_CAP
    s = d.sum(axis=-1, keepdims=True)
    a = own_ok & some_over & (s < 0)
    b = own_ok & some_over & (s > 0)
    return a, b


# =====================================================================
# Parties: same structure, wide parties
# =====================================================================
def composition_code(unit_sizes: Sequence[int]) -> int:
    """A team's unit-size composition encoded as one integer: number of solos + 5 x duos + 25 x trios + 125 x quads.
    Equal codes = same structure (e.g. 2+1+1 vs 2+1+1)."""
    c = 0
    for s in unit_sizes:
        c += 5 ** (s - 1)
    return c


def structure_ok(comp_a, comp_b, mirror_a, mirror_b):
    """While a party has queued for less than PARTY_MIRROR_MIN minutes (mirror_* = True means the team contains
    such a party), it may only be matched against an opponent with the same unit-size composition."""
    need = np.asarray(mirror_a, dtype=bool) | np.asarray(mirror_b, dtype=bool)
    return ~need | (np.asarray(comp_a) == np.asarray(comp_b))


def forced_over_flags(d, caps_a, caps_b, p: Params = DEFAULT):
    """A second kind of "carried": a player who is not relaxed (current cap is still POS_CAP: declined, or not yet
    asked) is placed at a position whose gap exceeds POS_CAP because the opponent at that position relaxed.
    Returns boolean arrays (team A, team B), by rank."""
    over = np.abs(np.asarray(d)) > p.POS_CAP
    return over & (np.asarray(caps_a) <= p.POS_CAP), over & (np.asarray(caps_b) <= p.POS_CAP)


def wide_teammate_carried(true_sum_diff, team_has_wide, member_is_wide):
    """Solos or other parties on the same team as a wide party (they get no boost): carried if, by true ratings,
    their team's sum d_i is negative. true_sum_diff = own team's true rating sum - opponent's true rating sum."""
    return (np.asarray(team_has_wide, dtype=bool) & ~np.asarray(member_is_wide, dtype=bool)
            & (np.asarray(true_sum_diff) < 0))


def mirror_active(unit_size, wait_s, p: Params = DEFAULT, high=False):
    """Whether this unit is still in its "same-structure opponents only" window (parties only).
    high = party with a high-tier member, uses HIGH_PARTY_MIRROR_MIN (None = same as other parties)."""
    window = np.full(np.shape(unit_size), p.PARTY_MIRROR_MIN, dtype=float)
    if p.HIGH_TIER_RATING is not None and p.HIGH_PARTY_MIRROR_MIN is not None:
        window = np.where(np.asarray(high, dtype=bool), p.HIGH_PARTY_MIRROR_MIN, window)
    return (np.asarray(unit_size) >= 2) & (np.asarray(wait_s, dtype=float) < window * 60.0)


# =====================================================================
# One match: all rules together
# =====================================================================
@dataclass
class TeamView:
    """A team of 4 after sorting into ranks (ranked by matchmaking rating)."""
    ratings: np.ndarray            # [4] matchmaking ratings (wide-party members boosted), high to low
    true_ratings: np.ndarray       # [4] true ratings in the same order
    caps: np.ndarray               # [4] each player's current cap
    pids: Tuple[int, ...]          # [4] player ids, by rank
    unit_of: Tuple[int, ...]       # [4] uid of each player's unit, by rank
    is_wide: np.ndarray            # [4] whether the player is a wide-party member
    protected: np.ndarray          # [4] whether the player was carried last match
    comp: int                      # unit-size composition code
    mirror: bool                   # the team has a party still in its same-structure window

    @property
    def has_wide(self) -> bool:
        return bool(self.is_wide.any())


def team_view(units: Sequence[Unit], now: float, carried_last: Dict[int, bool], p: Params = DEFAULT) -> TeamView:
    r, tr, c, pid, uo, wd = [], [], [], [], [], []
    for u in units:
        cap = unit_relax_cap(u, now, p)                         # the whole party shares one cap
        w = is_wide_party(u.ratings, p)
        for x, t, q in zip(mm_ratings(u, p), u.ratings, u.pids):
            r.append(x); tr.append(t); c.append(cap); pid.append(q); uo.append(u.uid); wd.append(w)
    if len(r) != 4:
        raise ValueError("a team must have exactly 4 players")
    order = np.argsort(-np.asarray(r), kind="stable")
    return TeamView(
        ratings=np.asarray(r)[order], true_ratings=np.asarray(tr)[order], caps=np.asarray(c)[order],
        pids=tuple(pid[i] for i in order), unit_of=tuple(uo[i] for i in order),
        is_wide=np.asarray(wd)[order],
        protected=np.array([carried_last.get(pid[i], False) for i in order], dtype=bool),
        comp=composition_code([u.size for u in units]),
        mirror=bool(any(mirror_active(u.size, now - u.enqueue_t, p, is_high_unit(u.ratings, p)) for u in units)))


def protection_ok(d, prot_any, prot_nonwide_any, has_wide, true_sum_diff, p: Params = DEFAULT):
    """A player carried last match must not be carried again this match:
    (1) if the match contains such a player, no position may exceed POS_CAP;
    (2) if such a player is a non-member teammate of a wide party, their team must not be at a disadvantage
        by true ratings (sum d_i must not be negative).
    true_sum_diff is the true-rating sum difference seen from this team."""
    ok1 = ~np.asarray(prot_any, dtype=bool) | (np.abs(np.asarray(d)) <= p.POS_CAP).all(axis=-1)
    ok2 = ~(np.asarray(prot_nonwide_any, dtype=bool) & np.asarray(has_wide, dtype=bool)
            & (np.asarray(true_sum_diff) < 0))
    return ok1 & ok2


@dataclass
class Evaluation:
    qualified: bool
    reasons: List[str]
    d: np.ndarray                  # position gaps (A - B), matchmaking ratings
    d_true: np.ndarray             # same ranks, true-rating differences
    cost: int
    limits: np.ndarray
    carried_a: np.ndarray
    carried_b: np.ndarray
    lanes: Tuple[int, ...] = field(default=(0, 0, 1, 1))


def evaluate(team_a: Sequence[Unit], team_b: Sequence[Unit], now: float,
             carried_last: Optional[Dict[int, bool]] = None, p: Params = DEFAULT,
             rng: Optional[np.random.Generator] = None,
             main_of: Optional[Dict[int, int]] = None) -> Evaluation:
    """Score one match under all rules: qualified or not (with reasons if not), cost, lane split, who is carried.
    main_of: family-sharing map "account -> main account"; two accounts of the same main may not be in one match."""
    carried_last = carried_last or {}
    main_of = main_of or {}
    A = team_view(team_a, now, carried_last, p)
    B = team_view(team_b, now, carried_last, p)
    d = position_diffs(A.ratings, B.ratings)
    d_true = position_diffs(A.true_ratings, B.true_ratings)
    ts = int(d_true.sum())
    lim = position_limits(A.caps, B.caps, p)
    reasons = []
    if not bool((np.abs(d) <= lim).all()):
        reasons.append("a position gap exceeds its allowed limit")
    prot_ok = (protection_ok(d, A.protected.any() or B.protected.any(), (A.protected & ~A.is_wide).any(),
                             A.has_wide, ts, p)
               & protection_ok(d, False, (B.protected & ~B.is_wide).any(), B.has_wide, -ts, p))
    if not bool(prot_ok):
        reasons.append("a player carried last match would be carried again")
    if not bool(structure_ok(A.comp, B.comp, A.mirror, B.mirror)):
        reasons.append("a party is still in its same-structure window and the team structures differ")
    mains = [main_of.get(q, q) for q in A.pids + B.pids]
    if len(set(mains)) < 8:
        reasons.append("the same player (or two family-sharing accounts of one main account) appears twice")
    ca, cb = carried_flags(d, p)
    fa, fb = forced_over_flags(d, A.caps, B.caps, p)
    ca = ca | fa | wide_teammate_carried(ts, A.has_wide, A.is_wide)
    cb = cb | fb | wide_teammate_carried(-ts, B.has_wide, B.is_wide)
    return Evaluation(qualified=not reasons, reasons=reasons, d=d, d_true=d_true, cost=int(match_cost(d)),
                      limits=lim, carried_a=ca, carried_b=cb, lanes=split_lanes(d, rng))
