# 排队时间模拟器 / Queue simulator

`simulate.py` 把真实对局里每个人的开局时间当作入队时间，用 `matchmaking/` 里的参考规则重新撮合，统计要多等多久、
撮合出的对局质量如何。输入是一张"每局一行"的对局表。结果在 `results/simulation/`。只依赖 numpy。

`simulate.py` takes each player's real match start as the enqueue time, re-matches everyone under the reference
rules in `matchmaking/`, and reports the extra waiting and the quality of the matches formed. Its input is a table
with one row per match. Results are in `results/simulation/`. It needs numpy only.

| 路径 Path | 内容 | Contents |
|---|---|---|
| `simulate.py` | 模拟和出表，两个档位（默认 / 严格）和若干变体 | simulation and reporting; two presets (default / strict) and several variants |
| `sample_data/` | 虚构的样例对局表（700 局）和生成脚本 | a fictional sample match table (700 matches) and the script that generates it |

## 用样例数据跑 / Run on the sample data

在仓库根目录下 / from the repository root:

```
python simulation/simulate.py --matches simulation/sample_data/sample_matches.csv.gz --out output/sample
```

几秒钟跑完，在 `output/sample/` 写出 `overview.csv`、`players.csv`、`relax.csv`、`party.csv`、`high_tier_wait.csv`。
样例是虚构数据，数字没有意义，只说明流程能跑通。`python simulation/sample_data/make_sample.py` 可以重新生成样例
（种子固定，内容不变）。

It finishes in a few seconds and writes the five tables to `output/sample/`. The sample is fictional; the numbers
mean nothing and only show that the pipeline works. `python simulation/sample_data/make_sample.py` regenerates the
sample (fixed seed, same content).

## 用真实数据跑 / Run on real data

先按根目录 README 的"复现汇总表"生成 `data/tables/matches_compact.csv.gz`，然后：
First build `data/tables/matches_compact.csv.gz` as described under "Reproducing the tables" in the top-level
README, then:

```
python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset default --variants base,party0,opt50,half_s1,half_s2,no_wide_rule
python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset strict --variants base
python tools/merge_simulation_tables.py
```

`--workers N` 指定进程数（默认 CPU 数减 1）。13 天的真实数据上，32 线程的台式机用 26 个进程：默认档六个变体约 8 分钟，
严格档约 11 分钟。输出默认在 `output/simulation/<档位>/`，其中的 `runs/` 和 `days.pkl` 是带玩家编号的中间文件，
不要提交，可以删。第三条命令把两次运行的表合并成 `output/simulation/*.csv`，和 `results/simulation/` 的排法一样。

`--workers N` sets the number of processes (default: CPU count minus 1). On the 13 days of real data, with 26
processes on a 32-thread desktop, the six default-preset variants take about 8 minutes and the strict preset about
11. Outputs go to `output/simulation/<preset>/`; the `runs/` folder and `days.pkl` inside are intermediate files
with player ids and must not be committed. The third command merges the two runs into `output/simulation/*.csv`,
laid out like `results/simulation/`.

### 变体 / Variants

| 变体 Variant | 含义 | Meaning |
|---|---|---|
| `base` | 档位原样 | the preset as is |
| `party0` | 车队不等同结构对手 | parties do not wait for same-structure opponents |
| `opt50` | 一半的单元接受放宽 | half of the units accept relaxation |
| `half_s1`、`half_s2` | 人数减半（整局整局去掉，两个种子） | half the population, removed as whole matches, two seeds |
| `no_wide_rule` | 不设宽幅车队规则 | no wide-party rule |
| `region` | 只和同地区匹配。**结果不可用**，见"局限" | only match within a region; **not usable**, see Limitations |

## 输入格式 / Input format

CSV（可以是 gzip 压缩），每行一局 4v4 自动匹配；以 `#` 开头的行忽略。
A CSV (optionally gzip-compressed) with one row per 4v4 automatch; lines starting with `#` are ignored.

| 列 Column | 含义 | Meaning |
|---|---|---|
| `match_id` | 可选；只用来给同一秒开局的对局排序 | optional; only orders matches that start in the same second |
| `startgametime` | 开局时间，Unix 秒（UTC） | match start, Unix seconds (UTC) |
| `a1_profile_id` … `a4_profile_id` | 盟军四名玩家的编号 | the four Allies players |
| `a1_oldrating` … `a4_oldrating` | 他们所用阵营的赛前分 | their pre-match ratings for the faction they played |
| `a1_region` … `a4_region` | 可选；地区代码，只有 `region` 变体用 | optional; region code, only needed for the `region` variant |
| `x1_…` … `x4_…` | 轴心四名玩家，同上 | the same for the four Axis players |

多余的列会被忽略。队内顺序无所谓，脚本会按分数排。
Extra columns are ignored. Player order within a team does not matter.

## 模拟是怎么做的 / How the simulation works

- 每人每局算一次入队，入队时间 = 这局真实的开局时间。所以**等待都是"比现在多等多久"**，不是真实排队时间。
- 车队是推断的：同一对玩家同一个 UTC 日里 2 局以上同队就算绑定，一队里绑定关系连成的小组是车队。
- 每个 UTC 日单独模拟，每 15 秒搜一次队列，模拟到次日 0 点后 20 分钟；当天最后 20 分钟入队的人不计入统计。
- 排到的人离开队列，不再回来。
- 随机种子固定（由日期和变体算出），重跑得到相同的表。

- Every player-match is one queue entry; enqueue time = the real match start. All waits are therefore **"extra
  waiting compared with the current system"**, not real queue times.
- Parties are inferred: two players on the same team in 2+ matches on the same UTC day are linked, and the linked
  groups within a team are its parties.
- Each UTC day is simulated separately; the queue is searched every 15 seconds until 20 minutes past midnight, and
  players who enqueue in the last 20 minutes of the day are excluded from the statistics.
- Players leave when matched and do not re-queue.
- Seeds are fixed (derived from the day and the variant), so reruns give the same tables.

## 局限 / Limitations

1. **等待是相对量。** 开放数据里没有排队时间。规则之间的比较可靠，绝对的等待时间不可靠。
   **Waits are relative.** The open data has no queue times. Comparisons between rule sets are reliable; absolute
   waits are not.
2. **没有重新排队。** 排队变慢对之后人流的影响没有模拟。
   **No re-queueing.** The feedback of slower matchmaking on later traffic is not modelled.
3. **车队是推断的。** 会把碰巧被匹配到一起两次的玩家也算成车队，车队数偏多。
   **Parties are inferred**, which also links some players who were merely matched together twice.
4. **每人每局只有一个分数。** 模拟里分不出单排分和组队分（规则代码里是分开的）。
   **One rating per player per match**, so solo and team ratings cannot be told apart in the simulation.
5. **每天单独模拟。** "上一局被带进"只在一天之内跟踪，跨午夜的没有防住（单独列出）。
   **Days are simulated separately**; "carried last match" is tracked within a day.
6. **搜索是启发式的。** 候选范围有限，结果是"至少能做到这样"，不是最优。
   **The search is heuristic**; results show what is at least achievable, not the optimum.
7. **宽幅车队的胜率是估计的。** 模拟里没有胜负，预期胜率来自开放数据上的回归。
   **Wide-party win rates are estimated** from a regression on the open data; the simulation has no outcomes.
8. **"只和同地区匹配"的结果不可用。** 真实人流里每个地区两边人数并不相等（约 8.5% 的人次是结构性多出来的），
   又没有重新排队，多出来的一边越积越多；等待反映的是这个，不是地区限制本身的代价。
   **The `region` variant is not usable**: within a region the two sides are not balanced in the real traffic
   (about 8.5% of entries are a structural surplus), and with no re-queueing the surplus piles up.
