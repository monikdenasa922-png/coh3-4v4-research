# -*- coding: utf-8 -*-
"""All tunable parameters. No number is hard-coded in the rule code; every value comes from here.

Two presets are provided (see the bottom of this file and PARAMETERS.md):
- DEFAULT / PRESETS["default"]: "at least one player opts in" + a faster relaxation schedule for units with a
  player rated 1600 or higher. This is the recommended rule set.
- STRICT / PRESETS["strict"]: "both players must opt in" + one schedule for everyone.

Values the specification did not fix, and which had to be chosen during implementation, are marked
"not fixed by the spec".
"""
from dataclasses import dataclass, replace
from typing import Optional, Tuple


@dataclass(frozen=True)
class Params:
    # ------------------------------------------------------------ scoring a match
    POS_CAP: int = 150
    """Maximum gap at each position in a qualified match (when not relaxed)."""

    RELAX_NEEDS_BOTH: bool = False
    """False (default preset): a position may exceed POS_CAP if at least one of the two players at that position has
    opted in to relaxation; the limit is the higher of their two current caps. A player who has not relaxed may
    therefore be placed at a position whose gap exceeds POS_CAP; this counts as "carried"
    (core.forced_over_flags) and the no-two-in-a-row protection applies.
    True (strict preset): both players must have opted in; the limit is the lower of their two caps."""

    # ------------------------------------------------------------ relaxation
    ASK_AT_MIN: float = 5.0
    """After how many minutes in queue the player is asked whether to accept relaxation (asked once)."""

    RELAX_STEPS: Tuple[Tuple[float, int], ...] = ((5.0, 200), (7.5, 250), (10.0, 300))
    """After opting in: when the queue time reaches the first number (minutes), the cap becomes the second number."""

    RELAX_AFTER_EVERY_MIN: float = 2.5
    """After the last step: every this many minutes ..."""

    RELAX_AFTER_STEP: int = 50
    """... the cap increases by this much, with no upper limit."""

    # ---- separate schedule for the high tier (enabled in the default preset)
    HIGH_TIER_RATING: Optional[int] = 1600
    """If some member of a unit has a true rating >= this, the unit uses the HIGH_* schedule and party window below.
    None = disabled (everyone uses the schedule above)."""

    HIGH_ASK_AT_MIN: float = 2.0
    """After how many minutes a high-tier unit is asked whether to accept relaxation."""

    HIGH_RELAX_STEPS: Tuple[Tuple[float, int], ...] = ((2.0, 200),)
    """High-tier relaxation steps (minutes, cap): asked at 2 minutes, 200 immediately on opting in."""

    HIGH_RELAX_AFTER_EVERY_MIN: float = 0.5
    """For high-tier units, after the last step: every this many minutes (every 30 seconds) ..."""

    HIGH_RELAX_AFTER_STEP: int = 50
    """... the cap increases by this much, with no upper limit."""

    HIGH_PARTY_MIRROR_MIN: Optional[float] = 0.0
    """Minutes during which a party with a high-tier member only accepts same-structure opponents
    (default 0 = no wait). None = same as PARTY_MIRROR_MIN."""

    OPT_IN_RATE: float = 1.0
    """Simulation only: share of units that accept relaxation when asked (also run at 0.5). In a live system the
    player decides."""

    # ------------------------------------------------------------ parties
    PARTY_MIRROR_MIN: float = 3.0
    """For the first this many minutes a party only accepts same-structure opponents (also run at 0)."""

    PARTY_SPREAD_LIMIT: int = 500
    """A party whose highest minus lowest rating exceeds this is a wide party."""

    WIDE_MM_BOOST: Tuple[int, int, int] = (135, 90, 70)
    """Points added to each wide-party member for matchmaking, by party size: (2 players, 3 players, 4 players).
    Ranking, position gaps, qualification (including the 150-point rule) and the expected score used in rating
    all use "own rating + this value". Solos and other parties on the same team get no boost.
    The smaller the party, the less a given boost raises the team average, so small parties get more.
    Calibrated on coh3stats.com open data (patch 3.0, strict party detection: 133 / 92 / 69, rounded to 5) to bring
    wide parties' win rate down to WIDE_TARGET_WIN; the calibration assumed the "both players opt in" rule
    (see results/simulation/README.md in the repository)."""

    WIDE_TARGET_WIN: float = 0.40
    """Target used to calibrate WIDE_MM_BOOST: wide parties should win somewhat less than half their matches."""

    # ------------------------------------------------------------ rating
    WIDE_RATING_FACTOR: float = 0.5
    """Multiplier on rating changes in matches with a wide party."""

    NEW_FACTION_OFFSET: int = 300
    """Starting rating for a new faction = the player's highest faction rating - this value."""

    DEFAULT_START: int = 1000
    """Starting rating for a player with no faction rating at all. Not fixed by the spec; 1000 is the current
    system's capped starting rating."""

    RATING_FLOOR: int = 0
    """Rating floor. The open data contains many players whose pre-match rating is 0 after hundreds of matches,
    which indicates the current system has a floor of 0."""

    PLACEMENT_GAMES: int = 7
    """Number of placement matches (counted per faction)."""

    PLACEMENT_K_FIRST: float = 400.0
    """K factor of the first placement match."""

    PLACEMENT_K_LAST: float = 172.0
    """K factor of the last placement match; linear in between (the decay rule).
    400 -> 172 linearly gives a total K of about 2002 over 7 matches; winning against equal-rated opponents gains
    K/2 per match, so a player who wins all placements goes from 1000 to about 2000."""

    K: float = 32.0
    """K factor after placement. An even match moves about +/-16 points, which matches the observed changes
    (+/-15-16) for players with 50+ matches in the open data."""

    ELO_SCALE: float = 400.0
    """The 400 in the Elo formula: a 400-point gap gives an expected score of about 91%."""

    # ------------------------------------------------------------ penalties
    BAN_LADDER_MIN: Tuple[int, ...] = (30, 240, 1440)
    """Ban lengths (minutes): 30 minutes for the first offence, 4 hours for the second, 24 hours from the third on
    (the last entry repeats)."""

    BAN_COUNT_WINDOW_DAYS: float = 30.0
    """Counting window: only leaves / AFKs within this many days count. The spec only says "adjustable"; 30 days
    is a placeholder (not fixed by the spec)."""

    # ------------------------------------------------------------ search (implementation detail, not a rule)
    TICK_S: int = 15
    """How often (seconds) the queue is searched."""

    POOL_OWN: int = 7
    """When building a match around the longest-waiting unit: closest candidate units taken on its own side per
    reference rating."""

    POOL_OPP: int = 9
    """Closest candidate units taken on the opposing side per reference rating."""

    POOL_PARTY: int = 3
    """In addition, for parties of each size (2, 3, 4), this many closest ones, taken separately for normal and wide
    parties, so that parties can find same-structure opponents."""

    # ------------------------------------------------------------ simulation (not a rule)
    ASSUMED_WAIT_S: int = 0
    """In the simulation, enqueue time = actual match start time - this value. Subtracting the same constant for
    everyone only shifts the whole queue in time and changes no result."""


DEFAULT = Params()
"""Default preset: at least one player opts in; high-tier (>= 1600) fast schedule; high-tier parties do not wait."""


def with_changes(p: Params = DEFAULT, **kw) -> Params:
    """Return a copy with some fields changed, e.g. with_changes(PARTY_MIRROR_MIN=0)."""
    return replace(p, **kw)


STRICT = with_changes(DEFAULT, RELAX_NEEDS_BOTH=True, HIGH_TIER_RATING=None)
"""Strict preset: both players must opt in (limit = lower cap) and everyone uses the same schedule
(5 min ask, 200 / 250 / 300 at 5 / 7.5 / 10 minutes, then +50 every 2.5 minutes)."""

PRESETS = {"default": DEFAULT, "strict": STRICT}
