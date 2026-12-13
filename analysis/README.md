# 分析脚本 / Analysis scripts

处理 coh3stats.com 开放数据的脚本。全部在仓库根目录下运行，按下面的顺序。读写位置在 `paths.py` 里统一配置：
原始文件和中间文件在 `data/`（不进版本库），结果表写到 `output/`，文件名和 `results/` 里的一一对应。

Scripts that process the coh3stats.com open data. Run them from the repository root in the order below. All
locations are set in `paths.py`: downloads and intermediate files go to `data/` (not tracked), result tables go to
`output/` under the same names as in `results/`.

环境变量 / Environment variables: `COH3_DATA_DIR`、`COH3_RAW_DIR`、`COH3_OUTPUT_DIR`（见 `paths.py`）。

## 运行顺序 / Order

| 步 | 命令 Command | 读 Reads | 写 Writes | 用时 Time（32 线程的台式机） |
|---|---|---|---|---|
| 1 | `python analysis/open_data/01_download.py` | coh3stats 开放数据 | `data/raw/` | 约 1 小时，看网速 |
| 2 | `python analysis/open_data/02_extract.py` | `data/raw/` | `data/daily/`（每天一个精简表，每名玩家一行，不含名字） | 8 分钟 |
| 3 | `python analysis/open_data/03_build_tables.py` | `data/daily/` | `data/tables/match_table_4v4 / _3v3.csv.gz`；`output/data_checks/filter_stats_*.csv` | 1.5 分钟 |
| 4 | `python analysis/open_data/04_check_against_site.py` | 对局表 | `output/data_checks/check_v2.2.5_against_site.csv` | 几秒 |
| 5 | `python analysis/open_data/05_wehrmacht_count.py` | 对局表 | `output/wehrmacht_count/wehrmacht_count_winrate.csv` | 几秒 |
| 6 | `python analysis/open_data/06_before_after.py` | 对局表、第 3 步的筛选统计 | `output/before_after/before_after.csv` | 几秒 |
| 7 | `python analysis/open_data/07_wehrmacht_count_intervals.py` | 对局表、第 5 步的表 | `output/wehrmacht_count/wehrmacht_count_intervals.csv` | 1.5 分钟 |
| 8 | `python analysis/matchmaking_status/01_extract.py` | `data/raw/`（2026-10-29 至 11-17） | `data/work/matchmaking_status/` | 半分钟 |
| 9 | `python analysis/matchmaking_status/02_build.py` | 上一步 | `output/matchmaking_status/daily_counts.csv`；`data/tables/matches_compact.csv.gz`（模拟器的输入） | 半分钟 |
| 10 | `python analysis/matchmaking_status/03_tasks.py` | 上一步 | `output/matchmaking_status/task1…6、8_*.csv` | 几秒 |
| 11 | `python analysis/matchmaking_status/04_task7_rematch.py` | 第 9 步 | `output/matchmaking_status/task7_rematch_simulation.csv` | 2.5 分钟 |
| 12 | `python analysis/recompute/recompute.py` | `data/daily/` | `output/recompute/recompute_*.csv` | 半分钟 |
| 13 | `python analysis/recompute/calibrate_wide.py` | `data/daily/` | `output/recompute/wide_boost_calibration.csv` | 半分钟 |

模拟的步骤见 `simulation/README.md`。全部跑完后：`python tools/compare_results.py` 把 `output/` 和 `results/` 逐格对比。
The simulation steps are in `simulation/README.md`. Afterwards `python tools/compare_results.py` compares
`output/` with `results/` cell by cell.

## 各脚本做什么 / What each script does

**`open_data/`**：全部 327 天。

- `01_download.py` 下载固定日期范围的每日文件。一次一个文件、间隔 3.5 秒，遇到异常响应就停。
- `02_extract.py` 把每天的 json 提取成精简表：对局、玩家编号、队伍、阵营、胜负、国家、赛前赛后分、场数。不取玩家名字。
- `03_build_tables.py` 筛选（自动匹配、人数齐全、一边全轴心一边全盟军、每人都有赛前分、胜负明确），整理成每局一行的对局表。
- `04_check_against_site.py` 用 2.2.5 的"轴心胜率 × 国防军人数"和 coh3stats 网站的数字核对。
- `05_wehrmacht_count.py` 分析 A：国防军人数与轴心胜率。原始胜率、平衡局胜率，以及控制两队分差的逻辑回归
  （用 numpy 实现的牛顿法，在 `common.py`）。
- `06_before_after.py` 分析 B：11 月 9 日、13 日两次匹配调整前后，4v4 和 3v3。
- `07_wehrmacht_count_intervals.py` 分析 A2：把分析 A 里各项胜率差的 95% 区间重算三遍（独立、按天聚类、按玩家聚类），
  取最宽的；附按天重抽样 300 次作核对（种子固定）。运行时会逐格核对点估计和第 5 步一致。

**`matchmaking_status/`**：2026-10-29 至 11-17 的 4v4 自动匹配，106,093 局。

- `01_extract.py`、`02_build.py` 提取、筛选、推断车队，写出模拟器用的精简对局表。这里**保留**赛前分为 0 的玩家。
- `03_tasks.py` 任务 1–6、8；`04_task7_rematch.py` 任务 7（重新匹配实验，用 numba）。各表内容见 `results/README.md`。

**`recompute/`**

- `recompute.py` 在 3.0 和 2.2.5 两段全量数据上重算五项：对位分差现状、头号位、车队、车队内分差、11 月调整。
- `calibrate_wide.py` 校准宽幅车队的匹配加分（`matchmaking/` 里的 `WIDE_MM_BOOST`）。

## 口径上要知道的几点 / Things to know

1. **两套筛选对赛前分 0 的处理不同。** `open_data/` 的对局表把 0 当作"没有分数"，所在对局不进表（4v4 共 5,096 局，0.39%）；
   后来确认 0 是分数下限，`matchmaking_status/` 和 `recompute/` 保留了这些对局。两边的局数因此略有出入，表里各自注明。
   The match tables in `open_data/` drop matches with a player at rating 0 (0.39% of 4v4); the later scripts keep
   them, because 0 turned out to be the rating floor rather than a missing value.
2. **车队是推断的**，数据里没有组队标记。`matchmaking_status/` 和 `recompute/` 用"同一对玩家 3 小时内 2 局以上同队"（宽）和
   "连着 3 局以上同队"（严）两种口径；模拟器用"同一天 2 局以上同队"。都会把一部分碰巧重复匹配到一起的人算成车队。
   Parties are inferred; there is no party flag in the data. Every definition used here also links some players
   who were merely matched together repeatedly.
3. **版本按 UTC 日期划分。** `v3.0` 标签里混有 11-05 上线前约 16 小时的对局。
   Patches are assigned by UTC date; the `v3.0` label includes about 16 hours of matches from before the patch.
4. **3.0 之后的数据只有 13 天。** 高分段（1600+、1800+）的格子局数少，很多标了"未确定"。
   Only 13 days of patch 3.0 are covered; many high-band cells are flagged undetermined.
5. 逻辑回归是用 numpy 写的牛顿法，没有用统计包。 The logistic regressions are a Newton solver written with numpy.
