# 前端工作区规则（frontend/）

本文件只作用于 `frontend/` 目录树。仓库级分支策略见根目录 `CONTRIBUTING.md`。

## 当前 worktree

- 主 worktree（`master`）：`D:\lixingjun\work-maxtech`，前端代码在其 `frontend/` 子目录。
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
- 一个功能点若同时改前后端，只开一个子 worktree，在其中同时改 `frontend/` 与 `backend/`，两边一起提交。

## 开工前

- 从最新 `master` 切分支；若分支已存在先 `git merge origin/master` 同步。
- `cd frontend && pnpm install`（依赖有变化时）。
- 确认当前分支：`git branch --show-current` 应为 `master`（主 worktree）或 `feat/<功能点>`。

## 提交前必须验证

```powershell
cd frontend
pnpm build      # tsc -b + vite build，必须通过
pnpm lint       # 必要时执行，不允许留新的 lint 错误
```

`pnpm build` 不通过就不要提交、不要合回。

## 涉及后端接口时

- 改动涉及后端接口（路径、字段、状态码、鉴权）时，必须在提交信息或任务说明里同时写清：对应的分支（同一 `feat/*` worktree 的 `backend/`）与契约内容（请求/响应字段、错误码）。
- 契约以“同一功能点同一个 worktree 一起改”为准；不要在前端侧先合并、后端侧后合并。
- 联调自测：后端 `uv run uvicorn maxtech_backend.main:app --reload`（8000），前端 `pnpm dev`（5173），访问 `http://localhost:5173/api/health` 应返回 `{"status":"ok"}`。Vite 已把 `/api` 代理到 8000 并保留前缀（`/api/*` 原样直通 `http://127.0.0.1:8000/api/*`，禁止加 `rewrite` 去前缀）。

## 完成与合回

- 在功能点 worktree 提交并推送（不主动开 PR）：

  ```powershell
  git add frontend
  git commit -m "feat(frontend): 中文描述"
  git push -u origin feat/<功能点>   # 需要远端备份时
  ```

- 在 `D:\lixingjun\work-maxtech` 执行 `git merge --no-ff feat/<功能点>` 合回 `master`，验证通过后 `git push origin master`。
- 合回 `master` 并验证通过后，立即删除子 worktree 与 `feat/*` 分支（本地和远程）。

## 边界

- 默认不改后端逻辑（`backend/`）；确有接口配合需求时，按“同点同 worktree”规则在同一个 worktree 的 `backend/` 下一起改、一起提交，并在提交信息里写明后端契约。
- 不改仓库根目录 `AGENTS.md`（只在 master 维护），也不在本目录新增根目录级规则文件。
- 提交信息沿用 `<type>(<scope>): 中文描述`，前端 scope 用 `frontend`。
