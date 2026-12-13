# -*- coding: utf-8 -*-
"""Penalties for leaving and AFK.

- A player who leaves or is AFK loses the match with a normal rating loss and no extra deduction
  (rating is settled in rating.py: put the account in forced_loss).
- Bans grow with each offence: BAN_LADDER_MIN (default 30 minutes, 4 hours, 24 hours; 24 hours from the third on),
  counting only offences within BAN_COUNT_WINDOW_DAYS days.
- After a teammate has left, the others may surrender or leave without a ban, but still lose the match;
  this exemption does not apply if they are in the same party as the player who left earlier.
- How AFK is detected is not implemented here: detect_afk() is only an interface, to be decided by the developer
  from in-game data.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from .params import Params, DEFAULT


@dataclass
class Participant:
    account: int
    team: int                       # 0 or 1
    party_id: Optional[int] = None  # same value for members of one party; None for a solo
    left_at: Optional[float] = None # time the player left (seconds); None if they did not leave
    afk: bool = False               # judged AFK (by detect_afk or the developer's data)
    surrendered: bool = False       # surrendered (not a leave; no penalty)


def detect_afk(match_telemetry) -> Dict[int, bool]:
    """Interface for AFK detection: takes one match's in-game data, returns {account: is AFK}.
    Not defined in this reference implementation: it needs in-game data such as command logs and resource use,
    and is left to the developer."""
    raise NotImplementedError("AFK detection is left to the developer, using in-game data")


class PenaltyBook:
    def __init__(self, p: Params = DEFAULT):
        self.p = p
        self.offences: Dict[int, List[float]] = {}   # account -> times (seconds) of each penalised offence

    def ban_minutes(self, account: int, now: float) -> int:
        """Ban length in minutes for this offence (by its count within the counting window)."""
        window = self.p.BAN_COUNT_WINDOW_DAYS * 86400.0
        prior = [t for t in self.offences.get(account, []) if now - t <= window]
        ladder = self.p.BAN_LADDER_MIN
        return ladder[min(len(prior), len(ladder) - 1)]

    def judge(self, players: Sequence[Participant], now: float):
        """Settle the penalties of one match. Returns (bans {account: minutes}, set of accounts that lose the match).

        Lose the match: players who left or were AFK (forced_loss for rating.apply_match).
        Exempt from a ban: a player who left after a teammate had already left, unless they are in the same party as
        that earlier leaver. An AFK player cannot claim the "teammate left first" exemption.
        """
        bans: Dict[int, int] = {}
        forced_loss = set()
        for x in players:
            if x.left_at is None and not x.afk:
                continue
            forced_loss.add(x.account)
            exempt = False
            if x.left_at is not None and not x.afk:
                earlier = [y for y in players if y.team == x.team and y.account != x.account
                           and y.left_at is not None and y.left_at < x.left_at]
                if earlier:
                    same_party = x.party_id is not None and any(y.party_id == x.party_id for y in earlier)
                    exempt = not same_party
            if not exempt:
                bans[x.account] = self.ban_minutes(x.account, now)
                self.offences.setdefault(x.account, []).append(now)
        return bans, forced_loss
