# 后端工作区规则（backend/）

本文件只作用于 `backend/` 目录树。仓库级分支策略见根目录 `CONTRIBUTING.md`。

## 当前 worktree

- 主 worktree（`master`）：`D:\lixingjun\work-maxtech`，后端代码在其 `backend/` 子目录（FastAPI + uv + Python 3.13，包名 `maxtech_backend`）。
- 功能点 worktree：`D:\lixingjun\临时\work-maxtech\feat-<功能点>`（放在主 checkout 之外）。

## 分支规则（只留 master 单主线）

- 仓库只有 `master` 一条长驻分支，不再使用 `lixj-code/前端`、`lixj-code/后端`。
- 新功能从最新 `master` 切 `feat/<功能点>`，子 worktree 建在 `D:\lixingjun\临时\work-maxtech\feat-<功能点>`：

  ```powershell
  cd D:\lixingjun\work-maxtech
  git pull
  git worktree add D:\lixingjun\临时\work-maxtech\feat-用户登录 -b feat/用户登录 master
  ```

- 同时活跃的功能点 worktree 控制在 2–3 个，按功能点拆分，不按文件拆分。
- 一个功能点若同时改前后端，只开一个子 worktree，在其中同时改 `backend/` 与 `frontend/`，两边一起提交。

## 开工前

- 从最新 `master` 切分支；若分支已存在先 `git merge origin/master` 同步。
- `cd backend && uv sync`（依赖有变化时）。
- 确认分支：`git branch --show-current` 应为 `master`（主 worktree）或 `feat/<功能点>`。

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
- 契约变更必须在同一 `feat/*` worktree 的 `frontend/` 同步修改，不允许后端单独合并导致前端调用中断。
- 健康检查接口固定为 `GET /health` 返回 `{"status":"ok"}`；前端经 Vite 代理访问的是 `/api/health`（`/api/*` 原样直通后端，不去前缀）。

## 完成与合回

- 在功能点 worktree 提交并推送（不主动开 PR）：

  ```powershell
  git add backend
  git commit -m "feat(backend): 中文描述"
  git push -u origin feat/<功能点>   # 需要远端备份时
  ```

- 在 `D:\lixingjun\work-maxtech` 执行 `git merge --no-ff feat/<功能点>` 合回 `master`，验证通过后 `git push origin master`。
- 合回 `master` 并验证通过后，立即删除子 worktree 与 `feat/*` 分支（本地和远程）。

## 边界

- 不改仓库根目录 `AGENTS.md`（只在 master 维护），不在本目录新增根目录级规则文件。
- 提交信息沿用 `<type>(<scope>): 中文描述`，后端 scope 用 `backend`。
- 不提交 `.venv/`、`__pycache__/`、`.pytest_cache/`、`.env` 等生成物。
