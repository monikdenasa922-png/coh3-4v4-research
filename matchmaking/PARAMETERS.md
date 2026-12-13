# 匹配规则参数表 / Matchmaking rule parameters

规则里的每个数字都是 `matchmaker/params.py` 里 `Params` 的一个字段，规则代码里没有写死的数。
提供两个档位：**默认档**（`DEFAULT`，推荐）和**严格档**（`STRICT`）。两档只有两处不同，表里用粗体标出。

Every number in the rules is a field of `Params` in `matchmaker/params.py`; nothing is hard-coded in the rule
code. Two presets are provided: **default** (`DEFAULT`, recommended) and **strict** (`STRICT`). They differ in two
places only, shown in bold.

```python
from matchmaker import DEFAULT, STRICT, PRESETS, with_changes
p = with_changes(DEFAULT, PARTY_MIRROR_MIN=0)     # 改任意字段 / change any field
```

## 1. 规则一览（中文）

**一局怎样算合格**

| 项目 | 数值 |
|---|---|
| 两队各按分数从高到低排成第 1–4 名，同名次的两人是一个"对位" | — |
| 每个对位的分差上限（没放宽时） | 150 分 |
| 超过 150 的条件，默认档 | 该对位**至少一人**选了放宽，上限取两人里**较高**的 |
| 超过 150 的条件，严格档 | 该对位**两人都**选了放宽，上限取两人里**较低**的 |
| 合格对局之间怎么挑 | 代价 = 各对位分差绝对值之和 + 四个分差代数和的绝对值，取最小 |
| 分路 | 四个名次分成两路的三种分法里，选"较大那一路的分差"最小的；相同则随机 |

**放宽时间表**（排队一段时间后问一次是否接受更大的对位分差）

| | 普通（两档相同） | 高分段（只在默认档） |
|---|---|---|
| 适用对象 | 所有人 | 排队单元里有人 ≥ 1600 分 |
| 多久后询问 | 5 分钟 | 2 分钟 |
| 选了放宽后的上限 | 5 分钟 200，7.5 分钟 250，10 分钟 300 | 立即 200 |
| 之后 | 每 2.5 分钟 +50，不封顶 | 每 30 秒 +50，不封顶 |
| 车队只找同结构对手的时间 | 3 分钟 | 0（不等） |

车队的放宽由队长决定，全队同一上限。

**车队和宽幅车队**

| 项目 | 数值 |
|---|---|
| 排队单元 | 单排，或 2–4 人车队；车队不拆 |
| 车队开头只接受同结构的对手（例如 2+1+1 对 2+1+1） | 前 3 分钟 |
| 宽幅车队 | 队内最高分减最低分超过 500 |
| 宽幅车队成员匹配时的加分 | 2 人车队每人 +135，3 人 +90，4 人 +70 |
| 加分用在哪 | 排名次、算对位分差、150 分规则、计分时的预期胜率 |
| 同队的单排和其他车队 | 不加分 |
| 加分的校准目标 | 宽幅车队胜率 40% |
| 有宽幅车队的对局，分数变化 | 减半，只计组队分 |

**被带进的保护**：上一局"被带进"的玩家，下一局不能再被带进。被带进有三种：自己的对位在 150 以内但别的对位超了、
本队吃亏；自己没放宽却被放到超过 150 的对位；宽幅车队的非成员队友，按真实分数本队吃亏。

**计分**

| 项目 | 数值 |
|---|---|
| 公式 | Elo，队伍用平均分算预期，分母 400 |
| 定段 | 每个阵营 7 局，K 值从 400 线性降到 172（全胜约从 1000 到 2000） |
| 定段后的 K 值 | 32 |
| 新阵营起步分 | 自己最高阵营分 − 300 |
| 完全没有分数的玩家 | 1000 |
| 分数下限 | 0 |
| 单排分和组队分 | 分开存 |
| 家庭共享的两个账号 | 共用分数，不进同一局 |

**中退和挂机**

| 项目 | 数值 |
|---|---|
| 结果 | 按输算，不额外扣分 |
| 禁赛时长 | 第 1 次 30 分钟，第 2 次 4 小时，第 3 次起 24 小时 |
| 计数周期 | 30 天（占位值，规则只说"可调"） |
| 有人中退后才离开的队友 | 不禁赛（但算输）；和中退者同车队的除外 |

## 2. 全部参数 / All parameters

| 参数 Parameter | 默认档 Default | 严格档 Strict | 含义 | Meaning |
|---|---|---|---|---|
| `POS_CAP` | 150 | 150 | 没放宽时每个对位的分差上限 | Maximum position gap when not relaxed |
| `RELAX_NEEDS_BOTH` | **False** | **True** | False：对位上一人放宽即可，上限取较高者；True：两人都要放宽，上限取较低者 | False: one relaxed player at a position is enough (limit = higher cap). True: both must have relaxed (limit = lower cap) |
| `ASK_AT_MIN` | 5 | 5 | 排队多少分钟后询问是否放宽（只问一次） | Minutes in queue before a unit is asked about relaxation (once) |
| `RELAX_STEPS` | (5, 200), (7.5, 250), (10, 300) | 同左 same | 选了放宽后：到第几分钟、上限变成多少 | After opting in: (minutes, cap) |
| `RELAX_AFTER_EVERY_MIN` | 2.5 | 2.5 | 最后一级之后，每隔多少分钟再加一次 | After the last step, the cap grows every this many minutes |
| `RELAX_AFTER_STEP` | 50 | 50 | 每次加多少，不封顶 | ... by this much, with no upper limit |
| `HIGH_TIER_RATING` | **1600** | **None** | 单元里有人达到这个分数就用高分段时间表；None = 不设高分段 | Units with a player at or above this use the HIGH_* schedule; None = no separate tier |
| `HIGH_ASK_AT_MIN` | 2 | （不用 unused） | 高分段：多少分钟后询问 | High tier: minutes before being asked |
| `HIGH_RELAX_STEPS` | (2, 200) | （不用 unused） | 高分段：选了立即 200 | High tier: 200 immediately on opting in |
| `HIGH_RELAX_AFTER_EVERY_MIN` | 0.5 | （不用 unused） | 高分段：每 30 秒加一次 | High tier: the cap grows every 30 seconds |
| `HIGH_RELAX_AFTER_STEP` | 50 | （不用 unused） | 高分段：每次加 50 | High tier: ... by 50 |
| `HIGH_PARTY_MIRROR_MIN` | 0 | （不用 unused） | 含高分段成员的车队只找同结构对手的分钟数（0 = 不等） | Minutes a high-tier party only accepts same-structure opponents (0 = no wait) |
| `PARTY_MIRROR_MIN` | 3 | 3 | 车队只接受同结构对手的分钟数 | Minutes a party only accepts same-structure opponents |
| `PARTY_SPREAD_LIMIT` | 500 | 500 | 队内分差超过这个数算宽幅车队 | Spread above which a party is "wide" |
| `WIDE_MM_BOOST` | (135, 90, 70) | 同左 same | 宽幅车队每名成员匹配时的加分，对应 2 / 3 / 4 人车队 | Matchmaking boost per wide-party member, for 2 / 3 / 4 players |
| `WIDE_TARGET_WIN` | 0.40 | 0.40 | 校准加分时用的目标胜率 | Target win rate used to calibrate the boost |
| `WIDE_RATING_FACTOR` | 0.5 | 0.5 | 有宽幅车队的对局，分数变化的倍数 | Rating-change multiplier in matches with a wide party |
| `NEW_FACTION_OFFSET` | 300 | 300 | 新阵营起步分 = 最高阵营分减这个数 | New faction starts at highest faction rating minus this |
| `DEFAULT_START` | 1000 | 1000 | 完全没有分数的玩家的起步分（规则没有规定，取现行系统的封顶起步分） | Start for a player with no rating at all (not fixed by the spec) |
| `RATING_FLOOR` | 0 | 0 | 分数下限 | Rating floor |
| `PLACEMENT_GAMES` | 7 | 7 | 定段局数（每个阵营分别计） | Placement matches, per faction |
| `PLACEMENT_K_FIRST` | 400 | 400 | 定段第 1 局的 K 值 | K factor of the first placement match |
| `PLACEMENT_K_LAST` | 172 | 172 | 定段最后一局的 K 值，中间线性变化 | K factor of the last placement match; linear in between |
| `K` | 32 | 32 | 定段后的 K 值 | K factor after placement |
| `ELO_SCALE` | 400 | 400 | Elo 公式里的 400 | The 400 in the Elo formula |
| `BAN_LADDER_MIN` | (30, 240, 1440) | 同左 same | 第 1、2、3 次及以后的禁赛分钟数 | Ban minutes for offence 1, 2, 3+ |
| `BAN_COUNT_WINDOW_DAYS` | 30 | 30 | 计数周期（占位值，规则没有规定） | Counting window for offences (placeholder; not fixed by the spec) |
| `OPT_IN_RATE` | 1.0 | 1.0 | 只用于模拟：被询问时接受放宽的单元比例（另跑了 0.5） | Simulation only: share of units that accept relaxation (also run at 0.5) |
| `TICK_S` | 15 | 15 | 搜索细节，不是规则：每隔多少秒搜一次队列 | Search detail, not a rule: seconds between queue searches |
| `POOL_OWN` | 7 | 7 | 搜索细节：己方取多少个最接近的候选单元 | Search detail: closest candidate units on the own side |
| `POOL_OPP` | 9 | 9 | 搜索细节：对方取多少个最接近的候选单元 | Search detail: closest candidate units on the opposing side |
| `POOL_PARTY` | 3 | 3 | 搜索细节：每种人数的车队另取多少个（普通和宽幅分开取） | Search detail: extra closest parties of each size (normal and wide separately) |
| `ASSUMED_WAIT_S` | 0 | 0 | 只用于模拟：入队时间 = 实际开局时间减这个数 | Simulation only: enqueue time = match start minus this |

## 3. Rules at a glance (English)

**When a match is qualified**

| Item | Value |
|---|---|
| Each team is sorted by rating into ranks 1–4; the two players of the same rank form a "position" | — |
| Maximum gap at each position (not relaxed) | 150 points |
| Exceeding 150, default preset | **at least one** of the two players has opted in to relaxation; limit = the **higher** of their caps |
| Exceeding 150, strict preset | **both** players have opted in; limit = the **lower** of their caps |
| Choosing among qualified matches | cost = sum of absolute position gaps + absolute value of their signed sum; lowest wins |
| Lane split | of the three ways to pair ranks into two lanes, the one minimising the larger lane's gap; ties at random |

**Relaxation schedule** (after some time in queue a unit is asked once whether it accepts wider gaps)

| | Normal (both presets) | High tier (default preset only) |
|---|---|---|
| Applies to | everyone | units with a player rated 1600 or higher |
| Asked after | 5 minutes | 2 minutes |
| Cap after opting in | 200 at 5 min, 250 at 7.5 min, 300 at 10 min | 200 immediately |
| Afterwards | +50 every 2.5 minutes, no upper limit | +50 every 30 seconds, no upper limit |
| Party waits for same-structure opponents | 3 minutes | 0 (no wait) |

A party's relaxation is decided by its leader; the whole party shares one cap.

**Parties and wide parties**

| Item | Value |
|---|---|
| Queueing unit | a solo player or a party of 2–4; parties are never split |
| A party only accepts same-structure opponents (e.g. 2+1+1 vs 2+1+1) | for the first 3 minutes |
| Wide party | highest minus lowest rating in the party exceeds 500 |
| Matchmaking boost per wide-party member | +135 in a party of 2, +90 in a party of 3, +70 in a party of 4 |
| Where the boost is used | ranking, position gaps, the 150 rule, expected score in rating |
| Solos and other parties on the same team | no boost |
| Calibration target | wide parties win 40% |
| Rating change in matches with a wide party | halved, team rating only |

**Protection**: a player who was "carried" in their last match cannot be carried in the next one. Three kinds of
carried: own gap within 150 but another position exceeds it and the team is behind; not relaxed but placed at an
own gap over 150; non-member teammate of a wide party whose team is behind by true ratings.

**Rating**

| Item | Value |
|---|---|
| Formula | Elo with team averages for the expected score, scale 400 |
| Placement | 7 matches per faction, K from 400 down to 172 linearly (all wins: about 1000 → 2000) |
| K after placement | 32 |
| New faction start | own highest faction rating − 300 |
| Player with no rating at all | 1000 |
| Floor | 0 |
| Solo and team ratings | stored separately |
| Two family-sharing accounts | share one rating and are never placed in the same match |

**Leaving and AFK**

| Item | Value |
|---|---|
| Outcome | counts as a loss, no extra deduction |
| Ban length | 30 minutes for the first offence, 4 hours for the second, 24 hours from the third on |
| Counting window | 30 days (placeholder; the rule only says "adjustable") |
| Teammates who leave after someone else left | not banned (but lose), unless in the leaver's party |

规则在代码里的位置见 `README.md`。 See `README.md` for where each rule lives in the code.
