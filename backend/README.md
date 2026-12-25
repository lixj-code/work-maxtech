# work-maxtech 后端

基于 FastAPI 的后端服务脚手架，使用 uv 管理依赖与虚拟环境。

本后端项目位于仓库的 `backend/` 子目录，所有命令都需要先进入 `backend/` 目录再执行：

```bash
cd backend
```

## 环境要求

- Python 3.13（见 `.python-version`，uv 会自动下载/使用对应版本）
- [uv](https://docs.astral.sh/uv/)

## 常用命令

以下命令均在 `backend/` 目录下执行：

```bash
# 安装依赖并创建虚拟环境
uv sync

# 启动开发服务
uv run uvicorn maxtech_backend.main:app --reload

# 运行测试
uv run pytest

# 代码检查
uv run ruff check .

# 代码格式化
uv run ruff format .
```

## 接口

- `GET /`：服务基本信息
- `GET /health`：健康检查，返回 `{"status": "ok"}`

## 目录结构

```
backend/
├── pyproject.toml
├── uv.lock
├── .python-version
├── .gitignore
├── README.md
├── src/maxtech_backend/
│   ├── __init__.py
│   └── main.py
└── tests/
    └── test_health.py
```
