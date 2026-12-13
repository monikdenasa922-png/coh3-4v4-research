# 汇总结果表 / Result tables

这里只有汇总统计：每一行是一个版本、分段、人数、时间段或参数档位的统计值。没有单局记录，没有玩家编号或名字。
除 `cohdb/` 外，所有表都由本仓库的脚本从 coh3stats.com 开放数据算出，可以按根目录 README 的步骤复现。
许可：CC BY 4.0（见根目录 `LICENSE-CC-BY-4.0.md`）。

Aggregate statistics only: each row is a statistic for a patch, rating band, player count, period or parameter
preset. There are no per-match records and no player ids or names. Except for `cohdb/`, every table is produced by
the scripts in this repository from the coh3stats.com open data and can be reproduced by following the top-level
README. Licence: CC BY 4.0.

## 目录 / Folders

| 目录 Folder | 内容 | Contents | 脚本 Script |
|---|---|---|---|
| `wehrmacht_count/` | 轴心队里国防军人数（0–4）与轴心胜率，按版本、分段分开，控制两队分差；`_intervals` 是胜率差的 95% 区间重算（三种口径取最宽） | Axis win rate by number of Wehrmacht players on the Axis team (0–4), by patch and rating band, controlling for the rating gap; `_intervals` recomputes the 95% intervals of the differences three ways and adopts the widest | `analysis/open_data/05`、`07` |
| `before_after/` | 2026 年 11 月两次匹配调整前后：分差、队内极差、分高一方胜率，4v4 和 3v3 | Before / after the two matchmaking adjustments of November 2026: rating gaps, in-team spread, win rate of the higher-rated side; 4v4 and 3v3 | `analysis/open_data/06` |
| `data_checks/` | 每天、每个版本筛掉了多少局、为什么；2.2.5 的数字和 coh3stats 网站对比 | How many matches were filtered out per day and per patch, and why; patch 2.2.5 checked against the coh3stats site | `analysis/open_data/03`、`04` |
| `matchmaking_status/` | 4v4 匹配现状（2026-10-29 至 11-17）：调整前后、每小时对局数和地区、分差与胜负、车队、跨阵营分数、分数涨跌、重新匹配实验、连胜连败后的留存 | The state of 4v4 matchmaking (2026-10-29 to 11-17): tasks 1–8, see below | `analysis/matchmaking_status/` |
| `recompute/` | 在全量开放数据上重算的五项：对位分差、头号位、车队、车队内分差、11 月调整；以及宽幅车队加分的校准 | Five analyses recomputed on the full open data, and the calibration of the wide-party boost | `analysis/recompute/` |
| `simulation/` | 参考规则的排队模拟：默认档、严格档和各变体的等待、合格率（四个位置都在 150 以内）、被带进比例，附 Wilson 95% 区间。说明见该目录的 `README.md` | Queue simulation of the reference rules: waits, share of matches with all four positions within 150, carried entries, with Wilson 95% intervals, for the default and strict presets and variants. See the `README.md` there | `simulation/simulate.py` |
| `cohdb/` | 来自 cohdb.com 的两个汇总数字，只作对照 | Two aggregate figures from cohdb.com, for comparison only | — |

## 读表须知 / Reading the tables

- 文件开头以 `#` 开始的行是注释：数据来源和一句说明。多数表是"长表"，第一列 `table` 区分里面的几张子表。
  Lines starting with `#` are comments (data source and a one-line description). Most files are long tables whose
  first column, `table`, separates several sub-tables.
- 比例的区间是 Wilson 95% 区间，按每局（或每人次）相互独立计算。同一批玩家反复出现，真实的不确定性更大一些；
  `wehrmacht_count_intervals.csv` 专门处理了这一点。
  Intervals on proportions are Wilson 95% intervals that treat matches (or player entries) as independent. The
  same players recur, so the real uncertainty is somewhat larger; `wehrmacht_count_intervals.csv` addresses this.
- 标注以 `undetermined_` 开头的格子：局数少于 100，或差别在 95% 误差范围以内（见下面的标注表）。
  Rows flagged `undetermined_...` have fewer than 100 matches or a difference within the 95% margin (see the flag table below).
- 版本标签带 v（`v2.5`），免得被表格软件读成数字。版本按对局开始的 UTC 日期划分，范围见 `DATA_SOURCES.md`。
  Patch labels carry a `v` so that spreadsheet software does not read them as numbers.
- 分段有两套：`wehrmacht_count/`、`before_after/` 用 0-799 / 800-1099 / 1100-1249 / 1250-1399 / 1400-1599 / 1600+
  （按全员平均分，和 coh3stats 网站一致）；其余用 <1000 / 1000-1199 / … / 1800+ 或 <1200 / … / 1800+。
  Two sets of rating bands are in use; each file's description says which one it uses.
- 等待时间都是"比现在多等多久"，不是真实排队时间。
  All waits are "extra waiting compared with the current system", not real queue times.
- CSV 是 UTF-8 编码、带 BOM。
  The CSV files are UTF-8 with a byte-order mark.

## `matchmaking_status/` 的各表 / Tables in `matchmaking_status/`

| 文件 File | 内容 | Contents |
|---|---|---|
| `daily_counts.csv` | 每天的对局数和逐步筛选后的局数 | matches per day and after each filter |
| `task1_before_after.csv` | 四个时间段 × 分段：四个位置都在 150 / 100 以内的比例、平均分差、最大对位分差、队内极差 | four periods × rating band: share of matches within 150 / 100 at every position, gaps, spreads |
| `task2_hourly_regions.csv` | 按 UTC 小时：对局数、国家和地区的人次占比、一局里有几个地区 | by UTC hour: matches, share of player entries by country and region, regions per match |
| `task3_gap_and_result.csv` | 分差与胜负：平均分高的一方的胜率；四个对位分差的逻辑回归系数 | rating gap vs outcome; logistic regression on the four position gaps |
| `task4_parties.csv` | 车队（推断，宽、严两种口径）：队伍构成、车队对散队的比例和胜率 | inferred parties (loose and strict definitions): compositions, party-vs-solo shares and win rates |
| `task5_cross_faction.csv` | 同一玩家不同阵营之间的分差分布（只有分布，没有玩家记录） | distribution of the rating gap between a player's factions (distribution only) |
| `task6_rating_changes.csv` | 起步分、每局分数变化的分布，11-13 调整前后 | starting ratings and per-match rating changes, before and after 13 November |
| `task7_rematch_simulation.csv` | 重新匹配实验：同一时间桶内的对局之间交换玩家，对局质量至少能改进多少 | re-matching experiment: how much quality could improve by swapping players between concurrent matches |
| `task8_streak_retention.csv` | 连胜 / 连败之后 60 分钟内、当天、第二天还打不打 | whether players keep playing after win / loss streaks |

## 列名说明 / Column guide

所有表的列名和取值都是英文。下面是 `wehrmacht_count/`、`before_after/`、`data_checks/` 里常见列的含义
（`matchmaking_status/`、`recompute/`、`simulation/` 的表在文件开头的说明行里解释了各自的列）。
All headers and values are in English. Common columns in `wehrmacht_count/`, `before_after/` and `data_checks/`:

| 列 Column | 含义 | Meaning |
|---|---|---|
| `table` | 长表里的子表名 | name of the sub-table inside a long table |
| `scope` / `patch` | 数据范围 / 游戏版本；`pooled(...)` 是三个版本合并 | data scope / patch; `pooled(...)` = three patches pooled |
| `mode` | 4v4 或 3v3 | 4v4 or 3v3 |
| `band` | 分段，按全员平均分；`ALL` 是全部分段 | rating band by the average rating of all players in the match; `ALL` = all bands |
| `n_wehrmacht` | 轴心队里国防军的人数（0–4） | number of Wehrmacht players on the Axis team (0–4) |
| `n_matches` | 局数 | number of matches |
| `axis_win_rate_pct`、`ci_lo_pct`、`ci_hi_pct` | 轴心胜率（%）和 Wilson 95% 区间 | Axis win rate (%) with its Wilson 95% interval |
| `diff_from_2_wehrmacht_pts` | 和"2 名国防军"那一组的胜率差（百分点） | win-rate difference from the 2-Wehrmacht group, percentage points |
| `term`、`coef`、`se`、`z` | 逻辑回归的项、系数（对数几率）、标准误、z 值 | logistic-regression term, coefficient (log-odds), standard error, z |
| `effect_win_rate_pts`、`effect_lo_pts`、`effect_hi_pts` | 系数折合成的胜率差（百分点）和区间 | the coefficient converted to win-rate points, with interval |
| `rating_gap`、`rating_gap_mean`、`rating_gap_median` | 两队分差（轴心平均分减盟军平均分）及其均值、中位数 | rating gap between the teams (Axis average minus Allies average), its mean and median |
| `contrast` | 对比，例如 `4_vs_2` 是 4 名国防军相对 2 名 | contrast, e.g. `4_vs_2` = 4 Wehrmacht players relative to 2 |
| `win_rate_diff_pts` | 胜率差（百分点） | win-rate difference, percentage points |
| `old_lo`、`old_hi` | 分析 A 原来的区间 | the interval originally reported by analysis A |
| `a_lo`…`c_hi` | 三种口径的区间：A 每局独立，B 按天聚类，C 按玩家聚类 | intervals three ways: A independent matches, B clustered by day, C clustered by player |
| `adopted_lo`、`adopted_hi`、`adopted_method` | 采用的区间（三种里最宽的）和它的口径 | the adopted interval (the widest of the three) and which method it is |
| `se_ratio_b_over_a`、`se_ratio_c_over_a` | B、C 的标准误除以 A 的 | standard error under B or C divided by that under A |
| `n_day_clusters` | 按天聚类的天数 | number of day clusters |
| `flag`、`old_flag`、`new_flag`、`note` | 标注和备注，见下 | flags and notes, see below |
| `period`、`date_utc`、`weekday`、`n_days` | 时间段、UTC 日期、星期（1 = 周一）、天数 | period, UTC date, weekday (1 = Monday), number of days |
| `max_minus_min_median`、`_p90` | 一局里最高分减最低分的中位数、90 分位 | median / 90th percentile of highest minus lowest rating in a match |
| `abs_gap_median` | 两队分差绝对值的中位数 | median absolute rating gap |
| `gap_lt25_pct`、`gap_lt50_pct`、`gap_gt100_pct` | 分差小于 25、小于 50、大于 100 的对局占比（%），各带区间 | share of matches with a gap below 25, below 50, above 100 (%), each with interval |
| `team_spread_median` | 队内最高分减最低分的中位数 | median of highest minus lowest rating within a team |
| `higher_side_win_rate_pct` | 平均分高的一方的胜率（%） | win rate of the higher-rated side (%) |
| `matches_per_day`、`*_incl_filtered` | 平均每天局数；带后缀的含被筛掉的对局 | matches per day; the suffixed columns include filtered-out matches |
| `removed_*`、`kept` | 各筛选条件剔除的局数、保留的局数 | matches removed by each filter, matches kept |
| `n_matches_here`、`n_matches_site`、`agrees` | 本表局数、coh3stats 网站局数、是否对上 | matches here, on the coh3stats site, and whether they agree |

标注 / Flags:

| 值 Value | 含义 | Meaning |
|---|---|---|
| `undetermined_small_n` | 局数少于 100 | fewer than 100 matches |
| `undetermined_within_margin` | 差别在 95% 误差范围以内 | the difference is within the 95% margin of error |
| `undetermined_diff_from_2_within_margin` | 和 2 人组的差在误差范围以内 | the difference from the 2-Wehrmacht group is within the margin |
| `undetermined_interval_contains_0` | 采用的区间包含 0 | the adopted interval contains 0 |
| `undetermined_small_n_no_regression` | 局数太少，没有做回归 | too few matches; no regression was fitted |
| `undetermined_no_matches`、`no_matches` | 没有对局 | no matches |

`wehrmacht_count_winrate.csv` 的子表 / sub-tables: `win_rate_all_matches`（全部对局，不控制分差 / all matches, gap not
controlled）、`win_rate_balanced_gap_lt25`、`win_rate_balanced_gap_lt50`（分差绝对值小于 25 / 50 的平衡局 / balanced
matches）、`rating_gap_axis_minus_allies`（各人数下的赛前分差 / pre-match gap by count）、`logit`（控制分差的逻辑回归 /
logistic regression controlling for the gap）。
`before_after.csv` 的子表 / sub-tables: `by_period`、`by_period_extra`（按实际生效时刻重切的三段 / three periods cut
at the observed change times）、`by_day`、`by_4h`。
