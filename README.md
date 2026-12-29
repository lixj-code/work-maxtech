# work-maxtech

跨境电商数据整理工具站（React + FastAPI 单仓）。业务工具既能通过网页跑「选输入 → 预检 → 起任务 → 看进度 → 取产物」，也保留了大部分命令行入口。

- 后端：`backend/`（Python 3.13 + uv + FastAPI + spawn 子进程 worker，默认端口 `8000`）
- 前端：`frontend/`（Vite + React 19 + TypeScript + React Router 8 + Tailwind v4，默认端口 `5173`，`/api` 代理到 `127.0.0.1:8000` 且**保留 `/api` 前缀**）
- 协作规则：[`CONTRIBUTING.md`](./CONTRIBUTING.md)（只保留 `master` 单主线，新功能从 `master` 切 `feat/<功能点>`）

## 1. 从零启动（联调三件套）

### 一键启动（推荐，Windows）

Windows 下直接双击仓库根目录的 `start-dev.bat` 即可；Git Bash 用户也可以执行 `./start-dev.sh`（逻辑相同）。脚本会：

- 分别用新窗口启动后端（`cd backend` → `uv run uvicorn maxtech_backend.main:app --port 8000 --reload`，带 `--reload` 后端代码改动自动重载）和前端（`cd frontend`，若 `node_modules` 不存在先 `pnpm install`，再 `pnpm dev`）；
- 启动前检测 `8000` / `5173` 端口是否已被占用：已占用时提示「端口已被占用，可能已在运行」并跳过对应窗口，不会重复起进程；
- 等待约 5 秒后自动打开浏览器 <http://localhost:5173> 。

停止服务：关闭新开的两个命令行窗口，或在各自窗口内按 `Ctrl+C`（`start-dev.sh` 在同一个终端按 `Ctrl+C` 即可）。

> 以下手动步骤保留，便于单独调试前后端或排查问题。

前置环境：

- **uv**（Python 包管理器；`backend` 要求 Python `>=3.13,<3.14`，uv 会自动找/装合适的解释器）
- **Node.js ≥ 20** 与 **pnpm**（已在 Node 26 / pnpm 12 下验证）

以下命令在 **Git Bash / PowerShell** 中均可执行。

### 第一步：启动后端（终端 1）

```bash
cd backend
uv sync
uv run uvicorn maxtech_backend.main:app --port 8000
```

> 若 8000 端口已被占用，先确认是不是旧 worktree 起的后端没关（`netstat -ano | grep :8000`），或换端口 `uv run uvicorn maxtech_backend.main:app --port 8001`（换端口时需同步改 `frontend/vite.config.ts` 的 proxy target）。

验证后端：

```bash
curl -s http://127.0.0.1:8000/api/health
# 期望返回: {"status":"ok","version":"0.1.0","pid":...,"port":8000,...}
```

### 第二步：启动前端（终端 2）

```bash
cd frontend
pnpm install
pnpm dev
```

浏览器打开 <http://localhost:5173> 。

### 第三步：验证前后端联调通过（终端 3）

```bash
curl -s http://127.0.0.1:5173/api/health
# 期望返回与上面相同的 JSON，而不是 Vite 的 index.html

# 写接口要带 X-Tool-Web: 1 请求头
curl -s http://127.0.0.1:8000/api/apps | python -c "import sys,json; print(len(json.load(sys.stdin)['apps']))"
```

若页面右上角出现「**Mock 数据**」角标，说明前端连不上后端（或响应不符合契约），回退到了内置 mock。请先排查后端是否在跑、端口是否对上，不要在 mock 数据上做业务测试。

> 停止服务：在运行 uvicorn / pnpm dev 的终端按 `Ctrl+C`。当前后端没有 `POST /api/shutdown` 路由，也不再使用老项目的 `.vbs` 启动器（老启动器默认 8765 端口，和新站无关）。

## 2. 测试与验证命令

| 范围 | 命令 | 说明 |
| --- | --- | --- |
| 后端全量测试 | `cd backend && uv run pytest` | `pyproject.toml` 已忽略 `tests/legacy`；覆盖 F1~F8 契约、工具与链路测试 |
| 后端只跑 F9 对拍回归 | `cd backend && uv run pytest tests/test_f9_parity.py` | 比对器自测 + 10 个合成 fixture 用例的老/新逐单元格对拍（实测约 25 秒全绿） |
| 后端代码检查 | `cd backend && uv run ruff check src/maxtech_backend scripts tests/test_f9_parity.py` | 新写的对拍脚本/测试保持零 ruff 告警 |
| 前端检查与构建 | `cd frontend && pnpm lint && pnpm build` | `pnpm build` 含 `tsc -b` 类型检查与 Vite 生产构建 |
| F9 新旧对拍脚本 | `cd backend && uv run python scripts/run_parity.py` | 起老/新两侧隔离子进程跑同一输入，刷新 `docs/对拍报告.md` 与差异 CSV/JSON |

`backend/tests/legacy/` 是从老仓拷入、依赖老 `web.*` / `lingxing_download.*` 的历史测试，暂时跳过，详见 `backend/tests/legacy/README.md`。

## 3. 11 个应用当前状态矩阵

更新时间：2026-12-29（基于最新 `master`，F5/F6/F7/F8 与 UI PR 均已合入；F9 对拍见下）。

| # | 应用 ID | 中文名 | 批次 | 代码 / 网页状态 | F9 新旧对拍结论 | 工具文档 |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | `relation_table` | 关系表 | F5 | ✅ 已合入 master | ✅ 通过（0 差异） | [`relation_table.md`](./docs/tools/relation_table.md) |
| 2 | `three_in_one` | 三合一汇总 | F5 | ✅ 已合入 master | ✅ 通过（0 差异） | [`three_in_one.md`](./docs/tools/three_in_one.md) |
| 3 | `sales_comparison_jijia` | 销量对比-积加 | F5 | ✅ 已合入 master（与领星入口共用模板与处理逻辑） | ✅ 通过（0 差异） | [`sales_comparison.md`](./docs/tools/sales_comparison.md) |
| 4 | `sales_comparison_lingxing` | 销量对比-领星 | F5 | ✅ 已合入 master（与积加入口共用模板与处理逻辑） | ✅ 通过（0 差异） | [`sales_comparison.md`](./docs/tools/sales_comparison.md) |
| 5 | `fba_inventory_health_report` | 库存状况报告 | F6 | ✅ 已合入 master | ✅ 通过（0 差异） | [`fba_inventory_health_report.md`](./docs/tools/fba_inventory_health_report.md) |
| 6 | `inventory_summary` | 库存表汇总 | F6 | ✅ 已合入 master | ✅ 通过（含颜色/批注/数字格式，0 差异） | [`inventory_summary.md`](./docs/tools/inventory_summary.md) |
| 7 | `c_product` | C类产品 | F6 | ✅ 已合入 master | ✅ 通过（0 差异） | [`c_product.md`](./docs/tools/c_product.md) |
| 8 | `outlet_recommendation` | 奥特莱推荐 | F7 | ✅ 已合入 master（PR #2） | ✅ 通过（0 差异） | [`outlet_recommendation.md`](./docs/tools/outlet_recommendation.md) |
| 9 | `outlet_split` | 奥特莱推荐-拆表 | F7 | ✅ 已合入 master（PR #2） | ✅ 通过（含颜色、公式数=0，0 差异） | [`outlet_split.md`](./docs/tools/outlet_split.md) |
| 10 | `operation_table` | 运营表 | F7 | ✅ 已合入 master（PR #2） | ✅ 通过（0 差异） | [`operation_table.md`](./docs/tools/operation_table.md) |
| 11 | `lingxing_download` | 领星导出 | F8 | ✅ 已合入 master（PR #4；`template=download`、`run_actions` 只建任务→下载两阶段已实现） | —（不在 run_parity 覆盖范围：需真实 ERP 登录与网络，已用合成数据 + preview 不碰网络测试覆盖） | [`lingxing_download.md`](./docs/tools/lingxing_download.md) |

对拍总结：F5+F6+F7 共 10 个入口、**10 个用例全部通过，逐单元格差异 0 条**，覆盖 15 个共同产物 xlsx、36 张 sheet、2,327 个单元格（比对值、公式、填充色、批注、数字格式；sheet 顺序与文件集合）。F8（`lingxing_download`）不在 run_parity 覆盖范围，原因：需真实 ERP 登录与网络，无法离线对拍，已用合成数据 + preview 不碰网络测试覆盖（`backend/tests/test_f8_lingxing.py`）。详见：

- [`docs/对拍报告.md`](./docs/对拍报告.md)
- [`docs/对拍差异.csv`](./docs/对拍差异.csv)（0 差异时只有表头）
- [`docs/对拍差异.json`](./docs/对拍差异.json)
- 对拍脚本与原理说明：[`backend/scripts/README.md`](./backend/scripts/README.md)

## 4. 文档索引

- 项目总览（业务数据流、目录结构、命令行入口）：[`docs/项目总览.md`](./docs/项目总览.md)
- 架构与排障（进程模型、API 清单、常见问题）：[`docs/架构与排障.md`](./docs/架构与排障.md)
- 迁移方案（F1~F9 波次契约与验收标准）：[`docs/迁移方案.md`](./docs/迁移方案.md)
- F9 对拍报告：[`docs/对拍报告.md`](./docs/对拍报告.md)
- 后端子目录 README（包结构、CLI、后端测试说明）：[`backend/README.md`](./backend/README.md)
- 前端子目录 README（前端环境变量、组件与页面说明）：[`frontend/README.md`](./frontend/README.md)
- 分支 / worktree 规范：[`CONTRIBUTING.md`](./CONTRIBUTING.md)
- 各应用工具文档（同时是网页「文档」页签的数据源，`GET /api/docs/{id}` 直接读这些文件）：
  - 数据处理/关系：`docs/tools/relation_table.md`、`docs/tools/three_in_one.md`、`docs/tools/sales_comparison.md`（销量对比-积加 / 销量对比-领星共用）
  - 库存相关：`docs/tools/fba_inventory_health_report.md`、`docs/tools/inventory_summary.md`、`docs/tools/c_product.md`
  - 奥莱与运营表：`docs/tools/outlet_recommendation.md`、`docs/tools/outlet_split.md`、`docs/tools/operation_table.md`
  - 领星导出：[`docs/tools/lingxing_download.md`](./docs/tools/lingxing_download.md)

## 5. 常用目录与配置速记

- 工作目录 `x`：默认 `D:\待整理\7`（可在设置页或 `PATCH /api/config` 修改，也可用 `WB_WORKSPACE` 环境变量覆盖）。
- 产物目录：`x\outputs\<应用名> yyyy-mm-dd HHMM\`（可用环境变量 `WB_OUTPUTS_DIR` 整体改到别处，用于泳道隔离或对比测试）。
- 后端运行状态（运行记录 JSON、上传暂存、配置文件）：`backend/state/`，不入 Git。
- 写接口必须带请求头 `X-Tool-Web: 1`（前端已自动带上），否则返回 `400 E_BAD_CLIENT`。
