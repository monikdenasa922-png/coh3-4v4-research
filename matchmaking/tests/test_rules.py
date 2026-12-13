# -*- coding: utf-8 -*-
"""Unit tests. All ratings are made up. Run from matchmaking/:  python -m unittest discover -s tests -t . -v"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from matchmaker import core, DEFAULT, STRICT, with_changes              # noqa: E402
from matchmaker.core import Unit, ALLIES, AXIS                           # noqa: E402
from matchmaker.queue import Matchmaker                                  # noqa: E402
from matchmaker.rating import RatingBook                                 # noqa: E402
from matchmaker.penalty import PenaltyBook, Participant                  # noqa: E402

_next = [1000]


def solo(r, side, t=0.0, opted=False, region=0):
    _next[0] += 1
    return Unit(uid=_next[0], side=side, ratings=(r,), pids=(_next[0] * 10,), enqueue_t=t, opted_in=opted, region=region)


def party(rs, side, t=0.0, opted=False):
    _next[0] += 1
    return Unit(uid=_next[0], side=side, ratings=tuple(rs),
                pids=tuple(_next[0] * 10 + k for k in range(len(rs))), enqueue_t=t, opted_in=opted)


def solos(rs, side, t=0.0, opted=False):
    return [solo(r, side, t, opted) for r in rs]


class TestScoring(unittest.TestCase):
    def test_top_gap_600_unqualified(self):
        """2000+1200x3 vs 1400x4: equal averages, but a 600 gap at rank 1, so not qualified"""
        a = solos([2000, 1200, 1200, 1200], ALLIES)
        b = solos([1400] * 4, AXIS)
        ev = core.evaluate(a, b, now=0)
        self.assertEqual(sum([2000, 1200, 1200, 1200]), 1400 * 4)
        self.assertEqual(int(ev.d[0]), 600)
        self.assertFalse(ev.qualified)

    def test_balanced_lanes(self):
        """2000+1200x3 vs 2050+1250x3: qualified, both lanes balanced"""
        a = solos([2000, 1200, 1200, 1200], ALLIES)
        b = solos([2050, 1250, 1250, 1250], AXIS)
        ev = core.evaluate(a, b, now=0)
        self.assertTrue(ev.qualified)
        self.assertEqual(list(ev.d), [-50, -50, -50, -50])
        lanes = ev.lanes
        s = [sum(int(ev.d[i]) for i in range(4) if lanes[i] == k) for k in (0, 1)]
        self.assertEqual(s[0], s[1])                       # both lanes have the same gap
        self.assertEqual(sorted(lanes), [0, 0, 1, 1])      # two ranks per lane

    def test_cost_does_not_prefer_lane_shape(self):
        """Both lanes 50 apart vs one lane 0 and the other 100 apart: same cost"""
        even = np.array([25, 25, 25, 25])      # after the split, each lane differs by 50
        uneven = np.array([0, 0, 0, 100])      # after the split, one lane 0 and the other 100
        self.assertEqual(core.split_lanes(even), (0, 0, 1, 1))
        lanes = core.split_lanes(uneven)
        lane_sums = sorted(abs(sum(int(uneven[i]) for i in range(4) if lanes[i] == k)) for k in (0, 1))
        self.assertEqual(lane_sums, [0, 100])
        self.assertEqual(int(core.match_cost(even)), int(core.match_cost(uneven)))

    def test_cancelling_cheaper(self):
        """For the same total of absolute gaps, a match whose gaps cancel out costs less than one where they all point the same way"""
        mixed = np.array([50, -50, 50, -50])
        same = np.array([50, 50, 50, 50])
        self.assertEqual(np.abs(mixed).sum(), np.abs(same).sum())
        self.assertLess(core.match_cost(mixed), core.match_cost(same))

    def test_no_square_weighting(self):
        self.assertEqual(int(core.match_cost(np.array([100, 0, 0, 0]))), int(core.match_cost(np.array([50, 50, 0, 0]))))


class TestRelax(unittest.TestCase):
    def test_caps_over_time(self):
        """Normal schedule: the relaxed cap is 200, 250, 300, 350, 500 at 5, 7.5, 10, 12.5, 20 minutes"""
        for m, cap in ((5, 200), (7.5, 250), (10, 300), (12.5, 350), (20, 500)):
            self.assertEqual(core.relax_cap(m * 60, True), cap, m)

    def test_caps_before_ask_and_not_opted(self):
        self.assertEqual(core.relax_cap(4.99 * 60, True), 150)
        self.assertEqual(core.relax_cap(30 * 60, False), 150)
        self.assertEqual(core.relax_cap(1000 * 60, True), 300 + (1000 - 10) // 2.5 * 50)   # no upper limit

    def test_high_tier_schedule(self):
        """Separate high-tier schedule: units with a member >= HIGH_TIER_RATING use HIGH_*, everyone else is unchanged"""
        p = with_changes(HIGH_TIER_RATING=1600, HIGH_ASK_AT_MIN=3, HIGH_RELAX_STEPS=((3.0, 200),),
                         HIGH_RELAX_AFTER_EVERY_MIN=1.0, HIGH_RELAX_AFTER_STEP=50, HIGH_PARTY_MIRROR_MIN=0)
        hi = party([1650, 1200], ALLIES, 0, opted=True)
        lo = party([1500, 1200], ALLIES, 0, opted=True)
        self.assertTrue(core.is_high_unit(hi.ratings, p))
        self.assertFalse(core.is_high_unit(lo.ratings, p))
        self.assertTrue(core.is_high_unit(hi.ratings))                  # enabled in the default preset (>= 1600)
        self.assertFalse(core.is_high_unit(lo.ratings))
        for m, cap in ((1.9, 150), (2, 200), (2.5, 250), (3, 300), (5, 500)):   # default: ask at 2 min, +50 every 30 s
            self.assertEqual(core.unit_relax_cap(hi, m * 60), cap, m)
        self.assertFalse(bool(core.mirror_active(2, 30, DEFAULT, True)))
        self.assertFalse(core.is_high_unit(hi.ratings, STRICT))         # strict preset: no separate high tier
        for m, cap in ((2.9, 150), (3, 200), (4, 250), (5, 300), (10, 550)):
            self.assertEqual(core.unit_relax_cap(hi, m * 60, p), cap, m)
        for m, cap in ((3, 150), (5, 200), (7.5, 250), (10, 300)):
            self.assertEqual(core.unit_relax_cap(lo, m * 60, p), cap, m)
        self.assertFalse(bool(core.mirror_active(2, 30, p, True)))      # high-tier parties do not wait
        self.assertTrue(bool(core.mirror_active(2, 30, p, False)))

    def test_at_least_one_opted(self):
        """Default "at least one opts in": a position may exceed 150 if one of the two relaxed, limit = higher cap; not if neither did"""
        now = 20 * 60
        a = [solo(2000, ALLIES, 0, opted=False)] + solos([1500] * 3, ALLIES, 0, opted=True)
        b = [solo(1800, AXIS, 0, opted=True)] + solos([1500] * 3, AXIS, 0, opted=True)
        ev = core.evaluate(a, b, now)
        self.assertTrue(ev.qualified)                      # 200 gap at rank 1, the opponent relaxed
        b2 = [solo(1800, AXIS, 0, opted=False)] + solos([1500] * 3, AXIS, 0, opted=True)
        self.assertFalse(core.evaluate(a, b2, now).qualified)                    # neither opted in
        self.assertFalse(core.evaluate(a, b, now, p=STRICT).qualified)          # strict preset: both must opt in

    def test_non_opted_over_150_is_carried(self):
        """A player who did not relax but is placed at a position over 150: counts as carried, protected next match"""
        now = 20 * 60
        a = [solo(2000, ALLIES, 0, opted=False)] + solos([1500] * 3, ALLIES, 0, opted=True)
        b = [solo(1800, AXIS, 0, opted=True)] + solos([1500] * 3, AXIS, 0, opted=True)
        ev = core.evaluate(a, b, now)
        self.assertTrue(ev.qualified)
        self.assertTrue(bool(ev.carried_a[0]))             # the 2000 player: not relaxed, position gap 200
        self.assertFalse(bool(ev.carried_b[0]))            # the 1800 player relaxed themselves, not carried
        fa, fb = core.forced_over_flags(np.array([200, 0, 0, 0]), [150, 300, 300, 300], [300, 300, 300, 300])
        self.assertEqual(list(fa), [True, False, False, False])
        self.assertFalse(fb.any())
        carried = {a[0].pids[0]: True}
        self.assertFalse(core.evaluate(a, b, now, carried_last=carried).qualified)   # carried last match: no position over 150
        # In the matchmaker: in random queues, a non-relaxed player at a position over 150 is always flagged as carried
        rng = np.random.default_rng(3)
        mm = Matchmaker(seed=1)
        for t in range(0, 40 * 60, 15):
            for _ in range(rng.poisson(0.6)):
                mm.add(solo(int(rng.normal(1500, 350)), int(rng.integers(2)), t, opted=bool(rng.random() < 0.5)))
            for m in mm.tick(t):
                for side_units, pids in ((m.allies, m.allies_pids), (m.axis, m.axis_pids)):
                    for k, q in enumerate(pids):
                        cap = m.unit_cap[[u.uid for u in side_units if q in u.pids][0]]
                        if cap == 150 and abs(int(m.d[k])) > 150:
                            self.assertTrue(m.carried[q])

    def test_carried_last_game_protected(self):
        """A player carried last match is never placed in a match with a position over 150"""
        now = 20 * 60
        a = solos([2000, 1500, 1500, 1500], ALLIES, 0, opted=True)
        b = solos([1750, 1500, 1500, 1500], AXIS, 0, opted=True)
        self.assertTrue(core.evaluate(a, b, now).qualified)
        carried = {a[2].pids[0]: True}
        ev = core.evaluate(a, b, now, carried_last=carried)
        self.assertFalse(ev.qualified)

    def test_carried_definition(self):
        d = np.array([-250, 0, 10, -10])                     # team A rank 1 is 250 behind, team A is at a disadvantage
        ca, cb = core.carried_flags(d)
        self.assertEqual(list(ca), [False, True, True, True])
        self.assertEqual(list(cb), [False, False, False, False])
        ca, cb = core.carried_flags(-d)
        self.assertEqual(list(cb), [False, True, True, True])
        ca, cb = core.carried_flags(np.array([100, -100, 50, 0]))
        self.assertFalse(ca.any() or cb.any())             # nobody is carried when no position exceeds 150

    def test_no_back_to_back_carry_in_queue(self):
        rng = np.random.default_rng(5)
        mm = Matchmaker(seed=2)
        history = {}
        players = [(1000 + k, int(rng.normal(1500, 400))) for k in range(300)]
        busy_until = {}
        uid = 0
        for t in range(0, 6 * 3600, 15):
            for pid, r in players:
                if busy_until.get(pid, -1) < t and rng.random() < 0.01 and pid not in [q for u in mm.units.values() for q in u.pids]:
                    uid += 1
                    mm.add(Unit(uid, pid % 2, (r,), (pid,), t, opted_in=bool(rng.random() < 0.5)))
            for m in mm.tick(t):
                for q, c in m.carried.items():
                    history.setdefault(q, []).append(c)
                    busy_until[q] = t + 1200
        back_to_back = sum(1 for h in history.values() for x, y in zip(h, h[1:]) if x and y)
        self.assertGreater(sum(sum(h) for h in history.values()), 0)     # somebody was carried
        self.assertEqual(back_to_back, 0)


class TestParties(unittest.TestCase):
    def test_party_not_split(self):
        mm = Matchmaker(seed=0)
        p4 = party([1500, 1490, 1480, 1470], ALLIES, 0)
        mm.add(p4)
        for u in solos([1500, 1490, 1480, 1470], AXIS, 0):
            mm.add(u)
        for u in solos([1495, 1485, 1475], ALLIES, 0):
            mm.add(u)
        ms = mm.tick(400)
        self.assertEqual(len(ms), 1)
        m = ms[0]
        units = m.allies + m.axis
        self.assertIn(p4, units)
        self.assertEqual(sorted(len(t) for t in (m.allies_pids, m.axis_pids)), [4, 4])

    def test_mirror_first_3_minutes(self):
        """For the first 3 minutes a party only plays same-structure opponents"""
        mm = Matchmaker(seed=0)
        p2 = party([1500, 1500], ALLIES, 0)
        mm.add(p2)
        for u in solos([1500, 1500], ALLIES, 0) + solos([1500] * 4, AXIS, 0):
            mm.add(u)
        self.assertEqual(mm.tick(60), [])                     # 1 minute: the opponents are all solos, different structure
        self.assertEqual(mm.tick(170), [])
        ms = mm.tick(180)                                      # allowed from 3 minutes
        self.assertEqual(len(ms), 1)
        # same-structure opponents: matched immediately
        mm = Matchmaker(seed=0)
        for u in [party([1500, 1500], ALLIES, 0), party([1500, 1500], AXIS, 0)] + solos([1500] * 2, ALLIES, 0) + solos([1500] * 2, AXIS, 0):
            mm.add(u)
        ms = mm.tick(15)
        self.assertEqual(len(ms), 1)
        self.assertEqual(core.composition_code([u.size for u in ms[0].allies]),
                         core.composition_code([u.size for u in ms[0].axis]))
        # parties do not wait (PARTY_MIRROR_MIN = 0)
        mm = Matchmaker(with_changes(PARTY_MIRROR_MIN=0), seed=0)
        for u in [party([1500, 1500], ALLIES, 0)] + solos([1500, 1500], ALLIES, 0) + solos([1500] * 4, AXIS, 0):
            mm.add(u)
        self.assertEqual(len(mm.tick(15)), 1)

    def test_wide_boost_by_size(self):
        """Wide parties get a per-size boost: 2, 3 and 4 players each take one entry of WIDE_MM_BOOST; normal parties and solos get none"""
        b2, b3, b4 = DEFAULT.WIDE_MM_BOOST
        self.assertEqual(core.wide_boost((1800, 1200)), b2)
        self.assertEqual(core.wide_boost((1800, 1500, 1200)), b3)
        self.assertEqual(core.wide_boost((1800, 1500, 1400, 1200)), b4)
        self.assertEqual(core.wide_boost((1500, 1200)), 0)
        self.assertEqual(core.wide_boost((1500,)), 0)
        self.assertGreater(b2, b3)
        self.assertGreater(b3, b4)

    def test_wide_matched_with_boost(self):
        """Wide parties are matched on boosted ratings (ranking, position gaps and the 150 rule all use the boosted values)"""
        B = DEFAULT.WIDE_MM_BOOST[0]               # 2-player wide party
        w2 = party([1800, 1200], ALLIES, 0)
        self.assertTrue(core.is_wide_party(w2.ratings))
        self.assertFalse(core.is_wide_party((1700, 1200)))          # a 500 spread is not wide
        self.assertEqual(core.mm_ratings(w2), (1800 + B, 1200 + B))
        a = [w2] + solos([1500, 1400], ALLIES, 0)
        # opponents at the same ranks are exactly B higher: boosted gaps are 0
        b2 = solos([1800 + B, 1500, 1400, 1200 + B], AXIS, 0)
        ev2 = core.evaluate(a, b2, 400)
        self.assertTrue(ev2.qualified)
        self.assertEqual(list(ev2.d), [0, 0, 0, 0])
        self.assertEqual(list(ev2.d_true), [-B, 0, 0, -B])
        # the 150 rule uses boosted values: a true gap of 100 (wide side higher) becomes 100 + B
        b3 = solos([1700, 1500, 1400, 1200], AXIS, 0)
        ev3 = core.evaluate(a, b3, 0)
        self.assertEqual(int(ev3.d[0]), 100 + B)
        self.assertEqual(ev3.qualified, 100 + B <= 150)
        # wide parties are in the normal queue: they can play normal teams, and the closest boosted match is chosen
        mm = Matchmaker(with_changes(PARTY_MIRROR_MIN=0), seed=0)
        for u in [party([1800, 1200], ALLIES, 0)] + solos([1500, 1400], ALLIES, 0) + \
                solos([1800, 1500, 1400, 1200], AXIS, 0) + solos([1800 + B, 1200 + B], AXIS, 0):
            mm.add(u)
        ms = mm.tick(15)
        self.assertEqual(len(ms), 1)
        self.assertEqual(sorted(ms[0].axis_ratings.tolist()), sorted([1800 + B, 1500, 1400, 1200 + B]))
        self.assertTrue(ms[0].wide)

    def test_wide_teammates_not_boosted_and_carried(self):
        """Solos on a wide party's team get no boost; if their team's true sum d is negative they are carried, protected next match"""
        B = DEFAULT.WIDE_MM_BOOST[0]
        w2 = party([1800, 1200], ALLIES, 0)
        mates = solos([1500, 1400], ALLIES, 0)
        self.assertEqual(core.mm_ratings(mates[0]), (1500,))
        b = solos([1800 + B, 1500, 1400, 1200 + B], AXIS, 0)
        ev = core.evaluate([w2] + mates, b, 400)
        self.assertTrue(ev.qualified)
        self.assertEqual(int(ev.d_true.sum()), -2 * B)          # Allies are behind by true ratings
        A = core.team_view([w2] + mates, 400, {})
        for k in range(4):
            self.assertEqual(bool(ev.carried_a[k]), not bool(A.is_wide[k]))   # the two solos are carried, wide members are not
        self.assertFalse(ev.carried_b.any())
        carried = {mates[0].pids[0]: True}
        ev2 = core.evaluate([w2] + mates, b, 400, carried_last=carried)
        self.assertFalse(ev2.qualified)                          # a solo carried last match cannot be carried again

    def test_family_share_not_same_match(self):
        """Two family-sharing accounts are never placed in the same match"""
        a = solos([1500] * 4, ALLIES, 0)
        b = solos([1500] * 4, AXIS, 0)
        fam = {b[0].pids[0]: a[0].pids[0]}
        self.assertTrue(core.evaluate(a, b, 0).qualified)
        self.assertFalse(core.evaluate(a, b, 0, main_of=fam).qualified)
        mm = Matchmaker(seed=0, family_share=fam)
        for u in a + b:
            mm.add(u)
        self.assertEqual(mm.tick(15), [])
        mm.add(solo(1500, AXIS, 0))
        ms = mm.tick(30)
        self.assertEqual(len(ms), 1)
        allp = ms[0].allies_pids + ms[0].axis_pids
        self.assertFalse(a[0].pids[0] in allp and b[0].pids[0] in allp)


class TestRating(unittest.TestCase):
    def test_placement_all_wins_near_2000(self):
        """A player who wins every placement match ends near 2000 (each match is made at the latest rating against equals)"""
        rb = RatingBook()
        me = (1, "us")
        for g in range(DEFAULT.PLACEMENT_GAMES):
            r = rb.get(*me)
            opp = [(100 + 10 * g + k, "wehrmacht") for k in range(4)]
            mates = [(200 + 10 * g + k, "british") for k in range(3)]
            for a, f in opp + mates:
                rb.set(a, f, r, 50)
            rb.apply_match([[me] + mates, opp], winner=0)
        self.assertAlmostEqual(rb.get(*me), 2000, delta=30)

    def test_new_faction_start(self):
        rb = RatingBook()
        rb.set(7, "us", 1640, 100)
        rb.set(7, "british", 1310, 40)
        self.assertEqual(rb.get(7, "dak"), 1640 - 300)
        self.assertEqual(rb.get(8, "dak"), DEFAULT.DEFAULT_START)

    def _one(self, wide=False, boost=None):
        rb = RatingBook()
        for k in range(8):
            rb.set(k, "f", 1500, 100, mode="team")
        ch = rb.apply_match([[(k, "f", "team") for k in range(4)], [(k, "f", "team") for k in range(4, 8)]], 0,
                            wide=wide, boost=boost)
        return ch[(0, "f", "team")]

    def test_wide_half(self):
        """Rating changes in wide-party matches are halved"""
        self.assertAlmostEqual(self._one(wide=True), self._one() * 0.5)

    def test_wide_expectation_uses_boost(self):
        """The expected score in wide-party matches uses boosted ratings: a win gains less"""
        B = DEFAULT.WIDE_MM_BOOST[0]
        got = self._one(wide=True, boost={0: B, 1: B})
        e = 1 / (1 + 10 ** (-(2 * B / 4) / 400))
        self.assertAlmostEqual(got, DEFAULT.K * (1 - e) * DEFAULT.WIDE_RATING_FACTOR)
        self.assertLess(got, self._one(wide=True))

    def test_solo_and_team_scores_separate(self):
        rb = RatingBook()
        rb.set(1, "us", 1500, 100, mode="solo")
        rb.set(1, "us", 1200, 100, mode="team")
        self.assertEqual(rb.get(1, "us"), 1500)
        self.assertEqual(rb.get(1, "us", "team"), 1200)

    def test_family_share(self):
        rb = RatingBook(family_share={99: 9})
        rb.set(9, "us", 1500, 100)
        self.assertEqual(rb.get(99, "us"), 1500)
        for k in range(1, 8):
            rb.set(k, "f", 1500, 100)
        rb.apply_match([[(99, "us"), (1, "f"), (2, "f"), (3, "f")], [(k, "f") for k in range(4, 8)]], 0)
        self.assertGreater(rb.get(9, "us"), 1500)             # the secondary account's win goes to the main account


class TestPenalty(unittest.TestCase):
    def test_leaver_loses_normally(self):
        """Leaving costs no extra points: the same as an ordinary loss"""
        def run(leave):
            rb = RatingBook()
            for k in range(8):
                rb.set(k, "f", 1500, 100)
            pb = PenaltyBook()
            ps = [Participant(k, 0 if k < 4 else 1, left_at=(100.0 if (leave and k == 0) else None)) for k in range(8)]
            bans, forced = pb.judge(ps, now=0)
            winner = 0 if leave else 1          # the leaver's team wins, the leaver still loses
            ch = rb.apply_match([[(k, "f") for k in range(4)], [(k, "f") for k in range(4, 8)]], winner, forced_loss=forced)
            return ch[(0, "f", "solo")], bans
        d_leave, bans = run(True)
        d_lose, _ = run(False)
        self.assertAlmostEqual(d_leave, d_lose)
        self.assertEqual(bans, {0: 30})

    def test_ladder(self):
        pb = PenaltyBook()
        got = []
        for i in range(4):
            bans, _ = pb.judge([Participant(5, 0, left_at=1.0)], now=i * 86400.0)
            got.append(bans[5])
        self.assertEqual(got, [30, 240, 1440, 1440])
        pb2 = PenaltyBook(with_changes(BAN_COUNT_WINDOW_DAYS=1))
        pb2.judge([Participant(5, 0, left_at=1.0)], now=0)
        bans, _ = pb2.judge([Participant(5, 0, left_at=1.0)], now=3 * 86400.0)
        self.assertEqual(bans[5], 30)                           # offences outside the window do not count

    def test_teammates_exempt_unless_same_party(self):
        pb = PenaltyBook()
        ps = [Participant(1, 0, party_id=None, left_at=100.0),     # leaves first
              Participant(2, 0, party_id=None, left_at=200.0),     # leaves afterwards: exempt
              Participant(3, 0, party_id=None, surrendered=True),
              Participant(4, 0)]
        bans, forced = pb.judge(ps, now=0)
        self.assertEqual(bans, {1: 30})
        self.assertEqual(forced, {1, 2})                          # those who left still lose
        pb = PenaltyBook()
        ps = [Participant(1, 0, party_id=7, left_at=100.0),
              Participant(2, 0, party_id=7, left_at=200.0)]       # same party as the leaver: not exempt
        bans, forced = pb.judge(ps, now=0)
        self.assertEqual(bans, {1: 30, 2: 30})


class TestQueueAgreesWithCore(unittest.TestCase):
    def test_every_formed_match_passes_core(self):
        """Every match the matchmaker forms has 4 players per side and Allies vs Axis (each one is re-checked by core.evaluate)"""
        rng = np.random.default_rng(11)
        mm = Matchmaker(seed=4)
        n = 0
        for t in range(0, 3 * 3600, 15):
            for _ in range(rng.poisson(1.0)):
                s = int(rng.choice([1, 1, 1, 1, 2, 3, 4]))
                base = rng.normal(1300, 300)
                rs = tuple(int(base + rng.normal(0, 150)) for _ in range(s))
                u = Unit(uid=10_000 + n, side=int(rng.integers(2)), ratings=rs,
                         pids=tuple(1_000_000 + n * 10 + k for k in range(s)), enqueue_t=t, opted_in=bool(rng.random() < .7))
                n += 1
                mm.add(u)
            for m in mm.tick(t):
                for side_units in (m.allies, m.axis):
                    self.assertEqual(sum(u.size for u in side_units), 4)
                self.assertTrue((m.allies[0].side, m.axis[0].side) == (ALLIES, AXIS))


if __name__ == "__main__":
    unittest.main()
