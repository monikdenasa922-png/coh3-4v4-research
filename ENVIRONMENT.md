# 环境说明 / Environment

## 中文

- **Python**：结果是用 Python 3.13 算的。`matchmaking/` 和 `simulation/simulate.py` 在 Python 3.9 及以上都能跑。
- **依赖**（`requirements.txt`，版本是算出本仓库结果时用的版本）：

| 包 | 版本 | 谁用 |
|---|---|---|
| numpy | 2.5.4 | 全部 |
| pandas | 3.1.1 | `analysis/` |
| numba | 0.68.0 | 只有 `analysis/matchmaking_status/04_task7_rematch.py` |
| requests | 2.34.2 | 只有下载脚本 `analysis/open_data/01_download.py` |
| scipy | 1.18.1 | 只有 `analysis/open_data/07_wehrmacht_count_intervals.py` 取 t 分布临界值；没装时用脚本里的内置表 |

- 只想跑单元测试和样例模拟：装 numpy 就够了（`pip install numpy`）。
- **系统**：在 Windows 11 上算的。代码不依赖操作系统，路径都是相对仓库根目录的。
- **硬件**：全量复现建议 16 GB 以上内存、多核 CPU、约 10 GB 可用磁盘（压缩后的原始数据 4.8 GB，中间文件 0.7 GB，模拟的中间输出约 0.5 GB，留一些余量）。
  单元测试和样例模拟在普通笔记本上几秒到几十秒。
- **随机性**：所有用到随机数的地方种子都是固定的（模拟按日期和版本定种子，区间重算的重抽样种子写在脚本里，
  样例数据种子为 7），重跑得到相同的表。

安装：

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (Linux / macOS)
pip install -r requirements.txt
```

## English

- **Python**: the results were produced with Python 3.13. `matchmaking/` and `simulation/simulate.py` run on
  Python 3.9 or later.
- **Packages** (`requirements.txt`, pinned to the versions the results were produced with): numpy (everything),
  pandas (`analysis/`), numba (the re-matching experiment in `analysis/matchmaking_status/` only), requests
  (the download script only), scipy (optional; only for t quantiles in the interval script, which falls back to a
  built-in table).
- For the unit tests and the sample simulation numpy alone is enough.
- **OS**: produced on Windows 11; nothing in the code depends on the operating system and all paths are relative
  to the repository root.
- **Hardware** for the full reproduction: 16 GB of memory or more, a multi-core CPU and about 10 GB of free disk.
- **Randomness**: every random draw uses a fixed seed, so reruns give the same tables.

Install with the four commands above.
