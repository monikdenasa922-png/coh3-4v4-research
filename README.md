# coh3-4v4-research

《英雄连 3》4v4 匹配与平衡研究 · Company of Heroes 3: 4v4 matchmaking and balance research

作者 / Author：星空Monika

---

## 中文

### 这是什么

这是一名玩家对《英雄连 3》（Company of Heroes 3）4v4 自动匹配和阵营平衡做的独立研究，全部基于公开数据。仓库里有三样东西：

1. **一套 4v4 匹配规则的参考实现**（`matchmaking/`）：把规则写成可以运行、可以逐条核对的代码，每个数字都是参数，附 29 个单元测试。
2. **排队时间模拟器**（`simulation/`）：把真实对局重新放进这套规则里撮合，看要多等多久、对局质量能提高多少。
3. **分析脚本和汇总结果表**（`analysis/`、`results/`）：处理 coh3stats.com 的开放数据，包括轴心队里国防军人数与胜率、
   匹配调整前后的对比、匹配现状统计等。

### 报告在哪里

研究写成了两份报告：**匹配报告**和**平衡报告**。公开版在 [`reports/`](reports/) 目录，中英文各一份（PDF）。
报告所依据的汇总表在 `results/`；平衡报告里的出兵时间和比例来自 cohdb.com 的录像数据，仓库里没有对应的表；按对局时长和按地图分开的胜率也没有对应的表。

### 目录

| 目录 | 内容 |
|---|---|
| `matchmaking/` | 匹配规则代码、参数表（`PARAMETERS.md`，中英文）、29 个单元测试 |
| `simulation/` | 排队时间模拟器 `simulate.py` 和虚构的样例数据 |
| `analysis/` | 处理 coh3stats 开放数据的脚本：下载、整理、各项分析 |
| `results/` | 汇总结果表：按版本、分段、同队人数、参数档位分开的胜率、合格率和区间 |
| `reports/` | 两份报告的公开版（中英文 PDF） |
| `tools/` | 对比结果、合并模拟表、发布前检查用的小工具 |
| `DATA_SOURCES.md` | 数据来源、日期范围、怎么获取 |
| `ENVIRONMENT.md` | Python 版本和依赖 |

### 安装环境

需要 Python 3.13（`matchmaking/` 和样例模拟在 3.9 以上都能跑）。

```
python -m venv .venv
.venv\Scripts\activate          (Windows；Linux / macOS 用 source .venv/bin/activate)
pip install -r requirements.txt
```

只跑单元测试和样例模拟的话，装 numpy 就够了。详见 `ENVIRONMENT.md`。

### 跑测试

```
python -m unittest discover -s matchmaking/tests -t matchmaking -v
```

29 个测试，约 10 秒，应当全部通过。

### 跑模拟器

不用下载任何数据，用仓库自带的虚构样例：

```
python simulation/simulate.py --matches simulation/sample_data/sample_matches.csv.gz --out output/sample
```

几秒钟后在 `output/sample/` 得到五张表（`overview.csv` 等）。样例是随机生成的，数字没有意义，只说明流程能跑通。
用真实数据跑的办法见 `simulation/README.md`。

### 复现汇总表

原始数据不随仓库分发，要先从 coh3stats.com 下载（日期范围见 `DATA_SOURCES.md`，共 327 天，压缩后约 4.8 GB）。
以下命令都在仓库根目录下运行，全程约需 10 GB 磁盘；在 32 线程的台式机上，下载之外的步骤合计约 35 分钟。

```
# 1. 下载和整理
python analysis/open_data/01_download.py
python analysis/open_data/02_extract.py
python analysis/open_data/03_build_tables.py
python analysis/open_data/04_check_against_site.py

# 2. 国防军人数与胜率、匹配调整前后、区间重算
python analysis/open_data/05_wehrmacht_count.py
python analysis/open_data/06_before_after.py
python analysis/open_data/07_wehrmacht_count_intervals.py

# 3. 匹配现状统计（同时生成模拟器的输入）
python analysis/matchmaking_status/01_extract.py
python analysis/matchmaking_status/02_build.py
python analysis/matchmaking_status/03_tasks.py
python analysis/matchmaking_status/04_task7_rematch.py

# 4. 五项重算和宽幅车队加分校准
python analysis/recompute/recompute.py
python analysis/recompute/calibrate_wide.py

# 5. 模拟（参考规则的两个档位）
python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset default --variants base,party0,opt50,half_s1,half_s2,no_wide_rule
python simulation/simulate.py --matches data/tables/matches_compact.csv.gz --preset strict --variants base
python tools/merge_simulation_tables.py

# 6. 和仓库里的结果逐格对比
python tools/compare_results.py
```

结果写到 `output/`，文件名和 `results/` 里的一一对应；最后一步会列出每张表是否一致。各步用时见 `analysis/README.md`。
随机种子都是固定的，重跑得到相同的表。`data/` 和 `output/` 不进版本库：`data/` 里的文件带有开放数据里的玩家编号，请不要提交或转发。

### 局限

- **全部基于公开数据。** 没有游戏内部数据，也没有官方匹配系统的实现细节；对现行系统的描述都是从对局结果反推的。
- **等待时间是"比现在多等多久"，不是真实排队时间。** 开放数据里没有入队时间，模拟把真实开局时间当作入队时间。
  规则之间的比较可靠，绝对的等待时间不可靠。
- **车队是从"反复同队"推断的。** 数据里没有组队标记，推断会把一部分碰巧重复匹配到一起的玩家也算成车队。
- 模拟里的人排到之后不再回来，排队变慢对后续人流的影响没有模拟。
- 3.0 版本之后的数据只有 13 天（2026-11-05 至 11-17），高分段的样本少，很多格子标了"未确定"。
- 相关不等于因果：国防军人数与胜率的关系控制了两队分差，但没有控制地区、组队、地图等因素。

更细的说明见 `simulation/README.md` 和 `analysis/README.md`。

### 许可

- **代码**：MIT 许可，版权所有 © 2026 星空Monika，见 `LICENSE`。
- **报告、图表和结果表**（`reports/`、`results/`）：CC BY 4.0，署名"星空Monika"，见 `LICENSE-CC-BY-4.0.md`。
- 使用结果表里的数字时，请同时注明"数据来源：coh3stats.com 开放数据"。

### 声明

这是玩家的独立研究，与 Relic Entertainment 没有关联，不代表其立场，也未经其认可。
《英雄连》（Company of Heroes）是其权利人的商标。数据来自 coh3stats.com 的开放数据，本仓库与 coh3stats.com、cohdb.com 也没有关联。

---

## English

### What this is

An independent player study of 4v4 automatch and faction balance in Company of Heroes 3, based entirely on public
data. The repository contains:

1. **A reference implementation of a set of 4v4 matchmaking rules** (`matchmaking/`): the rules as runnable code
   that can be checked line by line, with every number a parameter and 29 unit tests.
2. **A queue simulator** (`simulation/`): real matches are replayed through those rules to see how much longer
   players would wait and how much match quality would improve.
3. **Analysis scripts and aggregate result tables** (`analysis/`, `results/`): they process the coh3stats.com open
   data and cover the number of Wehrmacht players on the Axis team versus win rate, matchmaking before and after
   the November 2026 adjustments, the current state of matchmaking, and more.

### Where the reports are

The research is written up in two reports, a **matchmaking report** and a **balance report**. Their public
versions are in [`reports/`](reports/), each in Chinese and English (PDF). The tables they are based on are in
`results/`; the build timings and shares in the balance report come from cohdb.com replay data, and the
repository has no table for them, nor for its win rates split by game length and by map.

### Layout

| Folder | Contents |
|---|---|
| `matchmaking/` | Rule code, the parameter table (`PARAMETERS.md`, Chinese and English), 29 unit tests |
| `simulation/` | The queue simulator `simulate.py` and a fictional sample data set |
| `analysis/` | Scripts for the coh3stats open data: download, preparation, analyses |
| `results/` | Aggregate tables: win rates, qualified-match rates and intervals by patch, rating band, team composition and parameter preset |
| `reports/` | Public versions of the two reports (PDF, Chinese and English) |
| `tools/` | Helpers to compare results, merge simulation tables and check the repository before publishing |
| `DATA_SOURCES.md` | Data sources, date ranges, how to obtain the data |
| `ENVIRONMENT.md` | Python version and packages |

### Setup

Python 3.13 (`matchmaking/` and the sample simulation run on 3.9 or later).

```
python -m venv .venv
source .venv/bin/activate        (Windows: .venv\Scripts\activate)
pip install -r requirements.txt
```

For the unit tests and the sample simulation numpy alone is enough. See `ENVIRONMENT.md`.

### Running the tests

```
python -m unittest discover -s matchmaking/tests -t matchmaking -v
```

29 tests, about 10 seconds; all should pass.

### Running the simulator

No download needed; this uses the fictional sample shipped with the repository:

```
python simulation/simulate.py --matches simulation/sample_data/sample_matches.csv.gz --out output/sample
```

After a few seconds `output/sample/` holds five tables (`overview.csv` and others). The sample is randomly
generated, so the numbers mean nothing; it only shows that the pipeline works. For real data see
`simulation/README.md`.

### Reproducing the tables

The raw data is not distributed with the repository. Download it from coh3stats.com first (date ranges in
`DATA_SOURCES.md`; 327 days, about 4.8 GB compressed), then run the commands listed in the Chinese section above
("复现汇总表") from the repository root, in that order. About 10 GB of disk is needed, and on a 32-thread desktop everything after the download takes about 35 minutes. Results are written to
`output/` under the same names as in `results/`, and the last command, `python tools/compare_results.py`, reports
for each table whether it matches. Run times are listed in `analysis/README.md`. All random seeds are fixed, so a
rerun gives the same tables. `data/` and `output/` are not tracked; files in `data/` contain player ids from the
open data and should not be committed or passed on.

### Limitations

- **Public data only.** There is no in-game or internal data and no knowledge of how the official matchmaker is
  implemented; statements about the current system are inferred from match results.
- **Waits are "extra waiting compared with today", not real queue times.** The open data has no enqueue times, so
  the simulation uses each real match start as the enqueue time. Comparisons between rule sets are reliable;
  absolute waits are not.
- **Parties are inferred from players repeatedly sharing a team.** The data has no party flag, and the inference
  also links some players who were merely matched together more than once.
- Simulated players do not re-queue; the effect of slower matchmaking on later traffic is not modelled.
- Only 13 days of patch 3.0 are covered (2026-11-05 to 11-17); samples in the high rating bands are small and many
  cells are flagged as undetermined.
- Correlation is not causation: the Wehrmacht-count analysis controls for the rating gap between the teams, but
  not for region, parties or map.

More detail in `simulation/README.md` and `analysis/README.md`.

### Licence

- **Code**: MIT, Copyright © 2026 星空Monika, see `LICENSE`.
- **Reports, figures and result tables** (`reports/`, `results/`): CC BY 4.0, attribution "星空Monika", see
  `LICENSE-CC-BY-4.0.md`.
- When using figures from the result tables, please also credit "Data source: coh3stats.com open data".

### Disclaimer

This is independent research by a player. It is not affiliated with, endorsed by or representing
Relic Entertainment. Company of Heroes is a trademark of its respective owner. The data comes from the
coh3stats.com open data; this repository is not affiliated with coh3stats.com or cohdb.com either.
