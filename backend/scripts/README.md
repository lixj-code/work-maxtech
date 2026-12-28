# F9 新旧逐单元格对拍脚本说明

本目录存放 F9（迁移收尾）的对拍工具，用于验证「迁移到 React + FastAPI 单仓后的应用，输出是否与老项目工具站完全一致」。

- 覆盖范围：F5（`relation_table`、`three_in_one`、`sales_comparison`）+ F6（`fba_inventory`、`fba_inventory_health_report`、`inventory_summary`、`c_product`）+ F7（`outlet_recommendation`、`outlet_split`、`operation_table`）共 **10 个应用、12 个用例**。
- 不含 `lingxing_download`（F8 领星 ERP Playwright 导出，已合入 master）：**不在 run_parity 覆盖范围**，原因：需真实 ERP 登录与网络，无法离线对拍；已用合成数据 + preview 不碰网络测试覆盖（`backend/tests/test_f8_lingxing.py`）。
- 脚本只读业务代码、不写 `tools/` 任何文件；临时输入输出放系统临时目录（或 `--work-dir` 指定目录），不碰 `D:\待整理\7` 真实业务大目录。

## 文件组成

| 文件 | 作用 |
| --- | --- |
| `parity_cases.py` | 12 个用例的合成输入构造器（小而全的 fixture，覆盖多来源、多文件、别名表头、颜色批注、特殊分组与哨兵参数等） |
| `parity_worker.py` | 子进程 worker。按 `--side old/new` 只加载老仓或新仓一侧，真实跑 `resolve_inputs` → `RunContext` → `APP.run(ctx)` |
| `run_parity.py` | 主入口：调度两侧子进程 → 用 openpyxl 逐单元格比对 → 写 `docs/对拍差异.csv`、`docs/对拍差异.json`、`docs/对拍报告.md` |

## 怎么跑

前置条件：

1. 本仓后端已安装依赖：`cd backend && uv sync`。
2. 本机能访问老项目目录 `D:\lixingjun\maxtexh自动化`（脚本默认老仓路径；如放别处需改 `parity_worker.py` 里的 `OLD_PROJECT_ROOT` 与 `parity_cases.py` 里的 `OLD_FIXTURE_3IN1`）。老仓不需要预先建 `.venv`，因为子进程复用新仓 `backend/.venv` 的解释器，通过 `sys.path` 加载老仓 `web.*` / `tools.*` 代码（两侧在同一解释器与同一依赖版本下运行，排除第三方库版本漂移干扰）。
3. F7 插件（`operation_table` / `outlet_recommendation` / `outlet_split`）已在本分支或已合入 master。若在未包含 F7 的分支上运行，脚本仍可用 `--cases` 只跑前 9 个非 F7 用例。

运行命令（推荐在 Git Bash / PowerShell 中执行）：

```bash
cd backend
# 全量跑 12 个用例（实测约 23 秒），自动覆盖更新 docs/对拍报告.md 与差异清单
uv run python scripts/run_parity.py

# 只跑某几个用例
uv run python scripts/run_parity.py --cases relation_table three_in_one outlet_split

# 保留临时输入/输出目录以便人工打开 Excel 核对（默认跑完自动清理）
uv run python scripts/run_parity.py --work-dir D:\tmp\f9_parity --keep-work
```

退出码：任一侧子进程运行异常退出返回 `1`；两侧都跑通但存在差异时返回 `0`，并在报告与 CSV/JSON 中把结论标为「有差异（待人工判定）」——按**零算法改动原则**，不自动凑过、不改算法。

## 进程隔离与防污染设计

- 每个用例分别用 `subprocess.run` 启动 `--side old` 与 `--side new` 两个全新 Python 进程，并清掉环境变量 `PYTHONPATH`。
- `old` 子进程只 `sys.path.insert(0, "D:/lixingjun/maxtexh自动化")`，调用老仓 `web.inputs.resolve_inputs`、老仓 `web.execution.RunContext` 与 `web.apps.<id>.APP.run`。其中：
  - `sales_comparison` 积加口径对应老仓 `web.apps.sales_comparison.APP`（默认 `source=jijia`）；
  - 领星口径对应老仓 `web.apps.sales_comparison_lingxing.APP`（老站它是独立应用 `sales_comparison_lingxing`，新站合并为 `sales_comparison` 的 `source=lingxing` 槽位）。
- `new` 子进程只 `sys.path.insert(0, "backend/src")`，调用新仓 `maxtech_backend.inputs.resolve_inputs`、新仓 `RunContext` 与注册表中的 `APP.run`。若误 import 到 `maxtech_backend` 会直接进入老侧禁用清理。
- 两侧各自的 `workspace` 目录分开，避免 `resolve_inputs` / 配置文件读写相互覆盖。
- 两侧 `out_dir` 也分开，产物文件名如有日期后缀，因两侧同一秒内先后运行，跨午夜极罕见情形下若文件名日期不同会被记为「缺失/多余文件」，重跑即可。

## 比对口径（与老测试一致的校验标准）

用 `openpyxl.load_workbook(..., data_only=False)` 读取两套产物：

1. **文件集合**：两侧 `.xlsx` 文件名集合必须完全相同，缺失/多余均记差异。
2. **sheet 名称与顺序**：按 `sheetnames` 顺序比，顺序不同记 `sheet列表或顺序差异`，缺/多 sheet 记差异。
3. **值**：非公式格逐格比，数值容差 `1e-9`（避免浮点尾差），布尔与数值区分，`None`/NaN 等价，日期归一为字符串。
4. **公式**：比较 `data_type == 'f'` 单元格的公式字符串，统计两侧公式数；`outlet_split` 额外断言产物公式数为 `0`。
5. **填充色**：比较 `fill_type` + `fgColor`（rgb / indexed / theme+tint）。
6. **批注**：比较批注正文（不比作者与时间戳，避免元数据噪音）。
7. **数字格式**：比较 `number_format` 字符串（老 `test_inventory_summary.py` 明确校验此项）。

差异输出到 `docs/对拍差异.csv`（UTF-8 BOM，可直接用 Excel 打开）与 `docs/对拍差异.json`，字段为：
`case_id / app_id / file / sheet / cell / diff_type / old_value / new_value / detail`。

## 差异原因分类规则

报告对每一项非「通过」用例必须给出原因分类，只有以下几类，不允许「看起来差不多」：

- **实现 bug**：两侧同输入同参数下产物不一致，且确认是迁移 wiring（如漏传 `profile`、槽位包装错误、少写了样式逻辑）导致。处理方式：单独列出、按零算法改动原则在本 PR 醒目标注，业务 `tools/` 逻辑由负责人另行决定是否修。
- **测试夹具差异**：输入构造本身对两侧触发了不同分支（例如给老侧传了它没有的新槽位），属脚本/fixture 问题，应修 `parity_cases.py` 重跑，不改算法。
- **输入依赖差异**：产物依赖外部共享目录、系统时间、未随输入固定的外部文件或并发完成顺序等导致。应在 `parity_cases.py` 固定这些输入后重跑，并在此说明原差异来源。

## pytest 固化回归

`backend/tests/test_f9_parity.py` 调用同一套比对器（`compare_output_dirs` / `compare_sheet_cells`）做两层验证：

1. 纯本地合成测试：验证比对器对值、公式、填充色、批注、数字格式差异都能抓到（防止比对器「永远返回空差异」的假通过）。
2. 当老仓 `D:\lixingjun\maxtexh自动化` 可访问时，参数化跑**老侧真实 APP vs 新侧真实 APP** 的快速 fixture 对拍（全部 12 个用例都依赖合成小输入、不碰真实大表，因此都纳入了；若只想跑无老仓依赖的新侧冒烟，用 `pytest -k "not old_vs_new"`）。

```bash
cd backend
uv run pytest tests/test_f9_parity.py -v
```
