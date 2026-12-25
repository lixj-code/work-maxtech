# 后端工作区规则（backend/）

本文件只作用于 `backend/` 目录树。仓库级分支策略见根目录 `CONTRIBUTING.md`。

## 当前 worktree

- 路径：`D:\lixingjun\临时\work-maxtech\后端`
- 分支：`lixj-code/后端`，即**后端集成分支**（长驻）
- 后端代码在本 worktree 的 `backend/` 子目录：FastAPI + uv + Python 3.13，包名 `maxtech_backend`

## 分支规则

- 本 worktree 只提交到 `lixj-code/后端`，不要在这里切到别的分支提交。
- 功能点从本分支切 `feat/*` 子 worktree，不从 master 切。
- 子 worktree 建在本目录下，目录名 `feat-<功能点>`：

  ```powershell
  cd D:\lixingjun\临时\work-maxtech\后端
  git pull
  git worktree add feat-用户登录 -b feat/用户登录
  ```

- 同时活跃的功能点 worktree 控制在 2–3 个，按功能点拆分，不按文件拆分。
- 一个功能点若同时改前后端，只开一个子 worktree，在其中同时改 `backend/` 与 `frontend/`，两边一起提交。

## 开工前

- 先 `git pull` 同步 `lixj-code/后端`。
- `cd backend && uv sync`（依赖有变化时）。
- 确认分支：`git branch --show-current` 应为 `lixj-code/后端` 或 `feat/<功能点>`。

## 提交前必须验证

```powershell
cd backend
uv run pytest        # 现有测试在 tests/，至少 tests/test_health.py 必须通过
uv run ruff check .  # 代码检查
```

若某个功能点暂时没有对应测试，至少要保证应用可导入、可启动：

```powershell
uv run python -c "import maxtech_backend.main"
uv run uvicorn maxtech_backend.main:app --reload   # 手动访问 /health 确认返回 {"status":"ok"}
```

## 接口契约变更

- 新增/修改接口时，要在提交信息或任务说明里写清契约：路径、方法、请求体、响应体、错误码。
- 契约变更必须在前端侧同步（前端分支 `lixj-code/前端` 或同一 `feat/*` worktree 的 `frontend/`），不允许后端单独合并导致前端调用中断。
- 健康检查接口固定为 `GET /health` 返回 `{"status":"ok"}`；前端经 Vite 代理访问的是 `/api/health`（代理会去掉 `/api` 前缀）。

## 完成与合回

- 完成后在本 worktree 提交并推送：

  ```powershell
  git add backend
  git commit -m "feat(backend): 中文描述"
  git push origin lixj-code/后端
  ```

- 不主动开 PR。
- 集成分支每次合并后立即 commit 并 push；每隔一两天把 `lixj-code/后端` merge/rebase 一次 `master`。
- 功能点合回并验证通过后，再删子 worktree 与分支：

  ```powershell
  git worktree remove feat-用户登录
  git branch -d feat/用户登录
  git worktree prune
  ```

## 边界

- 不改仓库根目录 `AGENTS.md`（只在 master 维护），不在本目录新增根目录级规则文件。
- 提交信息沿用 `<type>(<scope>): 中文描述`，后端 scope 用 `backend`。
- 不提交 `.venv/`、`__pycache__/`、`.pytest_cache/`、`.env` 等生成物。
