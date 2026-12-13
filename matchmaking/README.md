# 4v4 匹配规则：参考实现 / 4v4 matchmaking rules: reference implementation

**这是参考实现，不是上线系统。** 它把一套 4v4 自动匹配规则写成可以运行、可以逐条核对的代码：每条规则是一个小的纯函数，
每个数字是一个参数。写法以易读和便于核对为先，没有考虑性能、规模和与线上服务的对接。
具体数值见 [PARAMETERS.md](PARAMETERS.md)（中英文）；在真实对局上的模拟结果见 `results/simulation/`。

**This is a reference implementation, not a production system.** It is the precise, runnable statement of a
proposed set of 4v4 automatch rules for Company of Heroes 3: every rule is a small pure function and every number
is a parameter. It is written for readability and for checking behaviour, not for performance, scale or
integration with live services. The values are listed in [PARAMETERS.md](PARAMETERS.md); results on real matches
are in `results/simulation/`.

Requirements: Python 3.9+ and numpy.

## Contents

| Path | What it is |
|---|---|
| `matchmaker/params.py` | All parameters in one dataclass, with a comment on every field; the two presets `DEFAULT` and `STRICT` |
| `matchmaker/core.py` | Scoring, lane split, relaxation, party and protection rules (pure functions) |
| `matchmaker/queue.py` | Queue and match search: given the units in queue, return the matches to start |
| `matchmaker/rating.py` | Rating: placement, new-faction start, wide-party halving, family sharing |
| `matchmaker/penalty.py` | Leaving and AFK penalties |
| `tests/test_rules.py` | 29 unit tests (all ratings made up) |
| `PARAMETERS.md` | The rule values as a readable table, in Chinese and English |

The queue simulator that replays real matches through these rules is in `simulation/`.

## Terms

- **Unit**: the smallest queueing entity, a solo player or a party of 2-4. A party is never split.
- **Rank / position**: each team's 4 players sorted by rating, high to low. Position gap `d_i` = team A's rank-i rating
  minus team B's rank-i rating.
- **Relaxation**: after some minutes in queue a unit is asked once whether it accepts wider position gaps; if it does,
  its cap grows over time.
- **Wide party**: a party whose highest minus lowest rating exceeds 500.
- **Carried**: a player who was put at a disadvantage by someone else's relaxation (three kinds, below). A player who
  was carried in their last match cannot be carried again in the next one.

## The rules and where they live

| Rule | Function(s) |
|---|---|
| A unit is a solo or a 2-4 party; parties are never split | `core.Unit`; `queue._fill_combos` only combines whole units |
| Each team sorted into ranks 1-4; position gap `d_i` | `core.rank_team`, `core.position_diffs` |
| Qualified: every `|d_i|` within the limit for that position (150 when not relaxed) | `core.position_limits`, `core.is_qualified` |
| To exceed 150, at least one of the two players at that position must have relaxed; limit = the higher cap (default preset). Strict preset: both must have relaxed; limit = the lower cap | `core.position_limits` (`RELAX_NEEDS_BOTH`) |
| Cost = `sum|d_i| + |sum d_i|` (no squaring); among qualified matches the cheapest wins | `core.match_cost` |
| Lane split: of the 3 ways to pair ranks into two lanes, pick the one minimising the larger lane's `|d_a + d_b|`; ties random | `core.split_lanes` |
| Relaxation schedule: asked at 5 min; on opting in 200 / 250 / 300 at 5 / 7.5 / 10 min, then +50 every 2.5 min, no upper limit | `core.relax_cap`, `core.unit_relax_cap` |
| High tier (default preset): a unit with a player rated 1600+ is asked at 2 min, 200 immediately, then +50 every 30 s; such parties do not wait for same-structure opponents | `core.is_high_unit`, `relax_cap(high=...)`, `mirror_active(high=...)` |
| A party's relaxation is decided by its leader; the whole party shares one cap | `Unit.opted_in` (one per unit), `core.team_view` |
| For the first 3 minutes a party only plays opponents with the same unit-size composition (e.g. 2+1+1 vs 2+1+1) | `core.composition_code`, `core.mirror_active`, `core.structure_ok` |
| Wide parties join the normal queue; each member is matched at "own rating + boost" (2 / 3 / 4 players: +135 / +90 / +70), used for ranking, gaps and the 150 rule | `core.is_wide_party`, `core.wide_boost`, `core.mm_ratings` |
| Solos and other parties on a wide party's team get no boost | `core.mm_ratings` |
| Carried, kind 1: own gap within 150, some position over 150, own team's `sum d_i` negative | `core.carried_flags` |
| Carried, kind 2: not relaxed, but placed at an own position over 150 because the opponent there relaxed | `core.forced_over_flags` |
| Carried, kind 3: non-member teammate of a wide party whose team is behind by true ratings | `core.wide_teammate_carried` |
| A player carried last match cannot be carried again | `core.protection_ok`; tracked in `queue.Matchmaker.carried_last` |
| Two family-sharing accounts are never placed in the same match | `Matchmaker(family_share=...)`, `core.evaluate(main_of=...)` |
| One match scored under all rules, with reasons when not qualified | `core.evaluate` |
| Searching the queue (candidate pools, cheapest qualified match around the longest-waiting unit) | `queue.Matchmaker.tick`, `_attempt` |
| Elo with team averages for the expected score | `rating.expected`, `rating.RatingBook.apply_match` |
| Placement: 7 matches per faction, K from 400 down to 172 linearly (all wins: 1000 -> about 2000) | `rating.k_value` |
| New faction starts at the player's highest faction rating - 300 | `rating.RatingBook.start_rating` |
| Solo and team ratings stored separately | `RatingBook` keys `(main account, faction, mode)` |
| Matches with a wide party: changes halved, team rating only, expected score uses boosted ratings | `apply_match(wide=True, boost=...)`, `rating.match_inputs` |
| A solo team beating a party gets no bonus | `apply_match` does not look at parties |
| Family sharing shares one rating | `RatingBook(family_share={account: main account})` |
| Leaving / AFK: the match counts as a loss, no extra deduction | `apply_match(forced_loss=...)`, list from `penalty.PenaltyBook.judge` |
| Bans grow per offence within a counting window | `penalty.PenaltyBook.ban_minutes` |
| Teammates who leave after someone else left are not banned (but lose), unless in the leaver's party | `penalty.PenaltyBook.judge` |
| AFK detection | `penalty.detect_afk`: an interface only, to be decided from in-game data |

## Quick example

Run from this folder (`matchmaking/`), or put this folder on `sys.path`.

```python
from matchmaker import DEFAULT
from matchmaker.core import Unit, evaluate, ALLIES, AXIS
from matchmaker.queue import Matchmaker

a = [Unit(1, ALLIES, (2000,), (11,), 0), Unit(2, ALLIES, (1200, 1200, 1200), (21, 22, 23), 0)]
b = [Unit(3 + k, AXIS, (1400,), (31 + k,), 0) for k in range(4)]
ev = evaluate(a, b, now=0)
print(ev.qualified, ev.reasons, ev.d)        # False: 600 gap at rank 1 (and the trio is still in its 3-minute window)

mm = Matchmaker(DEFAULT, seed=1)
for u in a + b:
    mm.add(u)
for m in mm.tick(now=15):                    # call once every TICK_S seconds; returns [] here, since these
    print(m.allies_pids, m.axis_pids, m.d, m.lane_of_player, m.carried)   # 8 players cannot form a qualified match
```

## Running the tests / 跑单元测试

From this folder (`matchmaking/`) / 在本目录下：

```
python -m unittest discover -s tests -t . -v
```

29 tests, about 10 seconds. 共 29 个测试，约 10 秒。测试里的分数都是虚构的。

From the repository root the same tests run with / 在仓库根目录下则是：

```
python -m unittest discover -s matchmaking/tests -t matchmaking -v
```

## Not covered

- Rating and penalty code are only unit-tested: the open data has no leave, AFK or family-sharing information.
- AFK detection is not implemented (`penalty.detect_afk` is an interface, to be decided from in-game data).
- The search is heuristic (limited candidate pools, `POOL_*`): results show what is at least achievable, not the
  optimum.
