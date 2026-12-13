# 数据来源 / Data sources

本仓库不分发任何原始数据，只有代码和汇总结果表。
This repository does not redistribute any raw data; it contains code and aggregate result tables only.

## 1. coh3stats.com 开放数据 / coh3stats.com open data

- 说明页 / About: https://coh3stats.com/other/open-data
- 文件地址 / File pattern: `https://storage.coh3stats.com/matches/matches-{时间戳}.json`
  （每个 UTC 日一个文件，时间戳是当天 0 点的 Unix 秒 / one file per UTC day, timestamp = Unix seconds at 00:00 UTC）
- 使用结果时请注明：**数据来源：coh3stats.com 开放数据**
  Please credit: **Data source: coh3stats.com open data**

### 用了哪些日期 / Date ranges used

全部日期和时间都是 UTC。下载日期是 2026-11-18。All dates and times are UTC. Downloaded on 2026-11-18.

| 组 Group | 游戏版本 Patch | 起 From | 止 To | 天数 Days | 备注 Notes |
|---|---|---|---|---|---|
| 1 | 3.0 及之前一周 / 3.0 and the week before | 2026-10-29 | 2026-11-17 | 20 | 3.0 在 2026-11-05 上线 / 3.0 went live on 2026-11-05 |
| 2 | 2.2.5 | 2026-01-29 | 2026-03-31 | 62 | |
| 3 | 2.4 | 2026-05-14 | 2026-07-28 | 75 | 2026-07-09 的文件不存在（404）/ the file for 2026-07-09 does not exist (404) |
| 4 | 2.1.5–2.1.7 | 2025-09-11 | 2025-11-27 | 78 | |
| 5 | 2.5 | 2026-07-29 | 2026-11-04 | 99 | 其中 7 天和第 1 组重合 / 7 days overlap with group 1 |

合计 327 个文件，未压缩 29.5 GB，gzip 压缩后 4.8 GB。327 files in total, 29.5 GB uncompressed, 4.8 GB gzipped.

各部分用到的范围 / What each part uses:

| 部分 Part | 日期 Dates | 对局数 Matches |
|---|---|---|
| `analysis/open_data/`（国防军人数、匹配前后 / Wehrmacht count, before-after） | 全部 327 天 / all 327 days | 4v4 自动匹配 1,299,117 局，进表 1,294,021 局 |
| `analysis/matchmaking_status/`（匹配现状 / matchmaking status） | 2026-10-29 至 2026-11-17 | 106,093 |
| `analysis/recompute/`（五项重算、宽幅车队加分校准 / recomputation, wide-party boost） | 3.0：2026-11-05 至 11-17；2.2.5：2026-01-29 至 03-31 | |
| `simulation/`（排队模拟 / queue simulation） | 2026-11-05 至 2026-11-17 | 75,913 |

### 怎么获取同样的数据 / How to get the same data

```
python analysis/open_data/01_download.py
```

脚本按上表的固定日期范围下载到 `data/raw/`（gzip 压缩保存，内容与原文件一致），已有的文件会跳过。
规矩写在脚本里：一次一个文件，两次请求间隔 3.5 秒；遇到 404 记为缺失并跳过；遇到其他非 200 或非 json 的响应立刻停下，
不重试、不换地址。全部下完大约需要 1 小时，取决于网速。
想先试一下：`python analysis/open_data/01_download.py 1 --only 2026-11-17`（只下一天，约 125 MB）。

The script downloads the fixed date ranges above into `data/raw/` (stored gzipped, content unchanged) and skips
files that are already there. It fetches one file at a time with 3.5 seconds between requests, records a 404 as a
missing day, and stops on any other non-200 or non-json response without retrying. The full download takes
roughly an hour. To try it first: `python analysis/open_data/01_download.py 1 --only 2026-11-17`.

`data/` 不进版本库。里面的文件带有开放数据里的玩家编号（profile_id），请不要提交或转发。
`data/` is not tracked. Its files contain player ids from the open data; please do not commit or pass them on.

### 字段口径 / How the fields are read

依据是数据本身和 cohstats/coh3-stats 仓库里的 `src/coh3/coh3-raw-data.ts`、`src/coh3/coh3-data.ts`。
Based on the data itself and on the two files above in the cohstats/coh3-stats repository.

| 字段 Field | 口径 Reading |
|---|---|
| `matchtype_id` | **23 = 4v4 自动匹配 / 4v4 automatch**；22 / 21 / 20 = 3v3 / 2v2 / 1v1。字段定义里 23 叫 `4V4_Unranked`，但带分数变化的 4v4 对局全部是 23，值 4 从未出现。 |
| `race_id` | 137123 国防军 Wehrmacht、198437 非洲军 DAK（轴心 Axis）；129494 美军 US Forces、203852 英军 British Forces（盟军 Allies） |
| `resulttype` | 1 赢 win，0 输 loss |
| `teamid` | 只有 0 和 1，哪边是轴心不固定，一律按 `race_id` 判边 / which team is Axis varies; sides are taken from `race_id` |
| `maxplayers` | 4v4 里恒为 16，判断 8 人要数玩家记录 / always 16 in 4v4; count the player records instead |
| `oldrating` | 该玩家该阵营该模式的赛前分。**0 是分数下限，不是缺失。** `analysis/open_data/` 的对局表当初把 0 当作缺失、剔掉了所在对局（占 0.39%）；其余脚本保留。 The pre-match rating; **0 is the rating floor, not a missing value.** The match tables in `analysis/open_data/` treated 0 as missing and dropped those matches (0.39%); the other scripts keep them. |
| `wins`、`losses` | 本局结算之后的数，赛前场数要减 1 / post-match counts; subtract 1 for games played before the match |
| `leaderboardregion_id` | 2074389 欧洲 Europe、2074390 北美 North America、2074436 中东 Middle East、2074437 亚洲 Asia、2074438 南美 South America、2074440 大洋洲 Oceania、2074441 非洲 Africa、2074442 未知 Unknown |
| 组队 Parties | **数据里没有组队标记。** 车队是从"反复同队"推断的，口径见各脚本和 README 的"局限"。 **There is no party flag.** Parties are inferred from players repeatedly sharing a team. |
| 玩家名字 Player names | 提取时就没有保留；结果表里没有任何玩家编号或名字 / never extracted; no result table contains player ids or names |

版本按对局开始时间的 UTC 日期划分（见上表）。数据显示 3.0 实际在 2026-11-05 约 16 时上线，11-13 的匹配调整约 17–18 时生效。
Patches are assigned by the UTC date of the match start. The data shows 3.0 actually went live at about 16:00 on
2026-11-05, and the 13 November matchmaking adjustment took effect at about 17:00–18:00.

## 2. cohdb.com

- 网站 / Site: https://cohdb.com
- 本研究早期用过一份来自 cohdb.com 的小规模抽样。**本仓库只保留由它算出的汇总结果**（每行是一个统计值），
  没有转存任何原始记录、单局记录或玩家记录，也不包含任何从 cohdb 取数据的脚本。
- 这些汇总结果在 `results/cohdb/`，每个文件开头注明"数据来源：cohdb.com"。它们只用作对照：
  同样的量后来都用 coh3stats 开放数据在全量上重算过（`results/matchmaking_status/`、`results/recompute/`）。

An early stage of this research used a small sample from cohdb.com. **Only aggregate figures derived from it are
kept here** (one statistic per row); no raw, per-match or per-player records were copied, and the repository
contains no script that fetches data from cohdb. The figures are in `results/cohdb/`, each file marked
"Data source: cohdb.com", and serve only as a comparison: the same quantities were later recomputed on the full
coh3stats open data.

## 3. 样例数据 / Sample data

`simulation/sample_data/sample_matches.csv.gz` 是**虚构数据**：700 局、一天，玩家编号是 1 到 1500，分数和时间都是随机数
（固定种子，由 `make_sample.py` 生成）。它只用来让模拟器不下载任何东西就能跑通，结果没有意义。

`simulation/sample_data/sample_matches.csv.gz` is **fictional**: 700 matches on one day, player ids 1 to 1500,
ratings and times drawn at random with a fixed seed by `make_sample.py`. It exists only so the simulator can run
without downloading anything; results on it mean nothing.
