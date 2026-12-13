# -*- coding: utf-8 -*-
"""Rating: plain Elo with the expected score computed from team averages, modified as follows:

- Placement: the first PLACEMENT_GAMES matches of each faction use a larger K (decreasing linearly from
  PLACEMENT_K_FIRST to PLACEMENT_K_LAST), so a player who wins every placement match goes from 1000 to about 2000.
  Ratings update immediately after each match, so the next match is made with the new rating.
- Starting rating for a new faction = max(player's faction ratings) - NEW_FACTION_OFFSET; DEFAULT_START if the
  player has no faction rating at all.
- Solo and team ratings are kept separately (key field mode: "solo" / "team"); a solo queues with the solo rating,
  a party with the team rating.
- Matches with a wide party: every player's change is multiplied by WIDE_RATING_FACTOR; wide-party members only
  count towards their team rating (the caller passes mode="team"); for the expected score, wide-party members use
  "rating + per-size boost" (the boost argument, core.wide_boost), consistent with matchmaking.
- A solo team beating a party gets no extra points (the rating never looks at whether the opponent is a party).
- Family sharing: given an "account -> main account" map, ratings are stored under the main account and wins and
  losses of both accounts go to the same rating.
- A player who leaves or is AFK loses this match (whatever the team result) with a normal rating loss and no extra
  deduction (see penalty.py).
"""
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .params import Params, DEFAULT


def expected(team_avg: float, opp_avg: float, p: Params = DEFAULT) -> float:
    """Expected score from the two team averages."""
    return 1.0 / (1.0 + 10.0 ** ((opp_avg - team_avg) / p.ELO_SCALE))


def k_value(games_before: int, p: Params = DEFAULT) -> float:
    """K factor for this match. games_before = matches already played on this faction (0 for the first)."""
    n = p.PLACEMENT_GAMES
    if games_before >= n:
        return p.K
    if n == 1:
        return p.PLACEMENT_K_FIRST
    f = games_before / (n - 1)
    return p.PLACEMENT_K_FIRST + (p.PLACEMENT_K_LAST - p.PLACEMENT_K_FIRST) * f


class RatingBook:
    """Rating store. Keys are (main account, faction, mode), mode being "solo" (solo rating) or "team" (team rating).
    Each player in a match is written as (account, faction) or (account, faction, mode); mode defaults to "solo"."""

    def __init__(self, p: Params = DEFAULT, family_share: Optional[Dict[int, int]] = None):
        self.p = p
        self.main_of = dict(family_share or {})      # account -> main account
        self.rating: Dict[Tuple[int, str, str], float] = {}
        self.games: Dict[Tuple[int, str, str], int] = {}

    def main(self, account: int) -> int:
        return self.main_of.get(account, account)

    def key(self, account: int, faction: str, mode: str = "solo") -> Tuple[int, str, str]:
        return (self.main(account), faction, mode)

    def set(self, account: int, faction: str, rating: float, games: int = 100, mode: str = "solo"):
        """Set a rating directly (importing existing ratings, or tests)."""
        k = self.key(account, faction, mode)
        self.rating[k] = float(rating)
        self.games[k] = games

    def get(self, account: int, faction: str, mode: str = "solo") -> float:
        """Get a rating; if this faction (in this mode) has none yet, create one with the starting-rating rule."""
        key = self.key(account, faction, mode)
        if key not in self.rating:
            self.rating[key] = self.start_rating(account, mode)
            self.games[key] = 0
        return self.rating[key]

    def start_rating(self, account: int, mode: str = "solo") -> float:
        """Starting rating for a new faction = the player's highest faction rating in the same mode - NEW_FACTION_OFFSET."""
        m = self.main(account)
        others = [r for (a, _f, md), r in self.rating.items() if a == m and md == mode]
        if not others:
            return float(self.p.DEFAULT_START)
        return float(max(self.p.RATING_FLOOR, max(others) - self.p.NEW_FACTION_OFFSET))

    def apply_match(self, teams: Sequence[Sequence[Tuple]], winner: int,
                    wide: bool = False, forced_loss: Iterable[int] = (),
                    boost: Optional[Dict[int, float]] = None) -> Dict[Tuple[int, str, str], float]:
        """Settle one match. teams = [[(account, faction) x4], [(account, faction) x4]], winner = 0 or 1.
        wide = the match contains a wide party (changes multiplied by WIDE_RATING_FACTOR).
        forced_loss = accounts that left or were AFK; they lose this match.
        boost = {account: points} added to those players' ratings for the expected score (wide-party members,
        core.wide_boost).
        Returns the rating change of every (main account, faction, mode).

        Expected scores use pre-match ratings; all changes are computed first and then applied together.
        If two family-sharing accounts are in the same match, both changes are added to the same rating (the
        matchmaker prevents this; see Matchmaker(family_share=...))."""
        forced = set(forced_loss)
        boost = boost or {}
        norm = [[(x[0], x[1], x[2] if len(x) > 2 else "solo") for x in t] for t in teams]
        pre = [[self.get(a, f, md) + boost.get(a, 0.0) for a, f, md in t] for t in norm]
        avg = [sum(x) / len(x) for x in pre]
        changes: List[Tuple[Tuple[int, str, str], float]] = []
        for ti, t in enumerate(norm):
            e = expected(avg[ti], avg[1 - ti], self.p)
            for a, f, md in t:
                key = self.key(a, f, md)
                won = (ti == winner) and a not in forced
                delta = k_value(self.games[key], self.p) * ((1.0 if won else 0.0) - e)
                if wide:
                    delta *= self.p.WIDE_RATING_FACTOR
                changes.append((key, delta))
        out: Dict[Tuple[int, str, str], float] = {}
        for key, delta in changes:
            self.rating[key] = max(float(self.p.RATING_FLOOR), self.rating[key] + delta)
            self.games[key] += 1
            out[key] = out.get(key, 0.0) + delta
        return out


def match_inputs(match, faction_of: Dict[int, str], p: Params = DEFAULT):
    """Turn a match from the matchmaker (queue.Match) into apply_match inputs:
    solos use their solo rating, party members (including wide parties) their team rating; wide-party members get
    core.wide_boost in the expected score.
    Returns (teams, wide, boost). faction_of = {account: faction played this match}."""
    from .core import wide_boost
    teams, boost = [], {}
    for side in (match.allies, match.axis):
        t = []
        for u in side:
            b = wide_boost(u.ratings, p)
            for q in u.pids:
                t.append((q, faction_of[q], "solo" if u.size == 1 else "team"))
                if b:
                    boost[q] = float(b)
        teams.append(t)
    return teams, bool(match.wide), boost
