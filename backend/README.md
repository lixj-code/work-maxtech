# work-maxtech 后端

FastAPI + uv + Python 3.13。业务层（`tools/`、`utils/`）从老项目原样拷贝，只调整了 import 路径。

所有命令均在 `backend/` 目录下执行：

```bash
cd backend
```

## 常用命令

```bash
# 安装依赖并创建虚拟环境
uv sync

# 启动开发服务（http://127.0.0.1:8000）
uv run uvicorn maxtech_backend.main:app --reload

# 运行测试
uv run pytest

# 代码检查
uv run ruff check .
```

## 命令行入口

业务工具保留命令行入口，新包路径为 `maxtech_backend.tools.<工具名>`：

```bash
uv run python -m maxtech_backend.tools.relation_table -d "D:\待整理\7\关系表"
uv run python -m maxtech_backend.tools.three_in_one --help
uv run python -m maxtech_backend.tools.c_product --help
```

可用工具包：`c_product`、`fba_inventory`、`fba_inventory_health_report`、`inventory_summary`、
`operation_table`、`outlet_recommendation`、`outlet_split`、`relation_table`、
`sales_comparison`、`three_in_one`。

领星导出包 `lingxing_download` 位于 `src/lingxing_download/`（F8 已合入），命令行入口为
`uv run python -m lingxing_download`。

> 老代码 docstring / argparse 里仍写着 `python -m tools.xxx`，实际请使用上面的新命令。

## 接口（契约 v1，挂 `/api` 前缀）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | `{status:"ok", pid, version}` |
| GET | `/api/apps` | AppSpec 列表，按 `category`、`order` 排序 |
| GET | `/api/apps/{id}` | 单个 AppSpec；未知 id 返回 404 |
| GET | `/api/config` | `{workspace, max_concurrent, upload_limits}` |
| GET | `/health`、`/` | 兼容老前端的健康检查与服务信息 |

预检、起任务（runs / preflight / SSE events / cancel / clear）、上传（uploads）、工作目录（workspace / fs），以及 F8 的选项预览（`POST /api/apps/{id}/preview`）与任务卡片动作（`POST /api/runs/{run_id}/actions/{action_id}`）接口均已挂载可用；详细路由见 [`../docs/架构与排障.md`](../docs/架构与排障.md)。对拍脚本用法见 [`scripts/README.md`](./scripts/README.md)。

- 写操作（非 GET）必须带请求头 `X-Tool-Web: 1`，否则 400（`E_BAD_CLIENT`）。
- CORS 仅允许本机 Vite 开发端口：`http://127.0.0.1:5173`、`http://localhost:5173`。

## 配置与目录

- 工作目录默认 `D:\待整理\7`，可用环境变量 `WB_WORKSPACE` 覆盖。
- 输入目录：`x\<应用输入子目录>`；产物目录：`x\outputs\<应用名> yyyy-mm-dd HHMM\`。
- 运行记录与上传暂存：`backend/state/runs/`、`backend/state/uploads/`（`state/` 已加入 `.gitignore`，不入库）。
- `WB_OUTPUTS_DIR` 可整体覆盖产物根目录。

## 测试说明

- `uv run pytest` 运行主测试集（业务工具测试 + API 契约测试）。
- `tests/legacy/` 是从老项目拷入、暂时依赖老 `web.*` / `lingxing_download.*` 的测试，
  当前由 `pyproject.toml` 的 `addopts = "--ignore=tests/legacy"` 跳过，详见 `tests/legacy/README.md`。

## 目录结构

```
backend/
├── pyproject.toml
├── uv.lock
├── src/maxtech_backend/
│   ├── main.py            # FastAPI 入口与 /api 路由
│   ├── config.py          # 配置、路径与命名规则
│   ├── specs.py           # AppSpec 契约 v1 声明层
│   ├── registry.py        # 扫描 apps/*.py 自动注册
│   ├── execution.py       # RunContext 等运行期结构
│   ├── apps/              # 应用插件 AppSpec（relation_table、three_in_one 等）
│   ├── tools/             # 业务工具包（原样拷贝）
│   └── utils/             # 公共工具（原样拷贝）
└── tests/
    ├── legacy/            # 暂未迁移的老测试
    └── ...
```
