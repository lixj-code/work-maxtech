# 贡献指南：分支策略与 worktree 规则

本仓库是单仓多目录结构：前端在 `frontend/`，后端在 `backend/`，前后端在同一个 Git 仓库里。
远程地址：`origin = git@github.com:lixj-code/work-maxtech.git`。

本文约定日常开发怎么切分支、worktree 放哪里、怎么合回去、合之前要验证什么。
所有规则以本文件为准，前端/后端的子目录规则见 `frontend/AGENTS.md` 与 `backend/AGENTS.md`。

## 1. 分支模型：只留 master 单主线

自 2026-12-25 起，本仓库采用**单主线模型**：只保留 `master` 一条长驻分支，不再设 `lixj-code/前端`、`lixj-code/后端` 集成分支（两条旧分支已合入 `master` 并删除）。

| 分支 | 角色 | 谁能提交 | 生命周期 |
| --- | --- | --- | --- |
| `master` | 唯一长驻主线，前后端完整代码都在上面 | 合入已验证的 `feat/*`（总监或负责人） | 长驻 |
| `feat/<功能点>` | 从 `master` 切出的短命功能分支 | 功能点开发，做完合回 `master` | 合回后删除 |

要点：

- `master` 是唯一对外可运行、可直接启动前后端服务的主线，保持前后端契约一致。
- 所有新功能、修复一律从最新 `master` 切 `feat/<功能点>`，不另外维护长期集成分支。
- `feat/*` 合回 `master` 后，立即删除分支和对应 worktree（本地与远程）。

## 2. 命名规则

- 功能分支：`feat/<功能点>`，例如 `feat/用户登录`、`feat/health-dashboard`。一个功能点一个分支，名字描述「做什么」，不描述「改了哪些文件」。
- worktree 目录名：`feat-<功能点>`，与分支后缀对应。
- 试验性临时分支用完直接删，不推远程。

## 3. worktree 放置与命名

主 worktree（`master`）固定放在：`D:\lixingjun\work-maxtech`。

功能点子 worktree **放在主 checkout 之外**，避免嵌套目录污染 `master` 的 `git status`：

`D:\lixingjun\临时\work-maxtech\feat-<功能点>`

创建方式（在 `D:\lixingjun\work-maxtech` 里执行）：

```powershell
cd D:\lixingjun\work-maxtech
git pull
git worktree add D:\lixingjun\临时\work-maxtech\feat-用户登录 -b feat/用户登录 master
```

Orca 里创建时，base branch 选 `master`，父 worktree 指定为 `master` 主 worktree：

```powershell
orca worktree create --name feat-用户登录 --base-branch master --parent-worktree "path:D:/lixingjun/work-maxtech"
```

新建 worktree 后执行依赖安装（Orca 钩子配了 `scripts/setup-worktree.ps1` 时会自动执行）：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File scripts/setup-worktree.ps1
```

## 4. 一个功能点一个 worktree

- 按**功能点**拆分 worktree，不按文件、不按前后端拆分。
- 一个功能点若同时改前后端，**只开一个子 worktree**，在同一个 worktree 里同时改 `frontend/` 和 `backend/`，一起提交、一起验证、一起合回。
- 同一时刻活跃的功能点 worktree 控制在 **2–3 个**。

## 5. 合并流程：feat -> master

```powershell
# 1. 在功能点 worktree 里开发、验证、提交推送
cd D:\lixingjun\临时\work-maxtech\feat-用户登录
git status                     # 确认在 feat/用户登录 分支
git add frontend backend
git commit -m "feat(用户登录): 新增登录页与登录接口"
git push -u origin feat/用户登录   # 需要远端备份时推送

# 2. 切回 master 主 worktree 合回
cd D:\lixingjun\work-maxtech
git pull
git merge --no-ff feat/用户登录

# 3. 合完跑第 7 节验证，通过后立即推送 master
git push origin master
```

- 不主动开 PR（除非负责人明确要求）。
- `master` 上每次合入后立即验证、推送，保证本地与远程 `master` 一致。
- 若多个功能并行：后合的功能在合入前先把最新 `master` merge 进自己的 `feat/*` 分支，解完冲突、跑完验证再合回 `master`。

## 6. 推送纪律

- `master` 已推送的提交不做 `rebase`、不 `force push`。
- 只有自己本地、未推送的 `feat/*` 分支可以 rebase；已推送的 `feat/*` 也用普通 merge 同步。
- 冲突处理原则：理解两边意图后保留双方有效改动，不用 `--ours`/`--theirs` 整侧丢弃。

## 7. 合回 master 前的验证清单

### 前端

```powershell
cd frontend
pnpm install      # 依赖有变化时执行
pnpm lint
pnpm build        # tsc -b + vite build，必须通过
```

### 后端

```powershell
cd backend
uv sync
uv run pytest     # 全部测试必须通过
```

### 联调

- 后端：`cd backend && uv run uvicorn maxtech_backend.main:app --port 8000`（8000）
- 前端：`cd frontend && pnpm dev`（5173）
- 访问 `http://127.0.0.1:5173/api/health` 应返回 `{"status":"ok",...}`。Vite 把 `/api/*` 原样代理到后端 `http://127.0.0.1:8000/api/*`（不加 rewrite 去前缀）。

三项都通过才合入并推送 `master`。`uv run ruff check .` 作为代码质量参考持续清理（存量迁移代码的格式类告警不阻塞功能合并，但新写的代码不应新增告警）。

## 8. 功能点清理

功能点合回 `master` 并验证推送后，删除 worktree 与分支：

```powershell
cd D:\lixingjun\work-maxtech
git worktree remove D:\lixingjun\临时\work-maxtech\feat-用户登录
git branch -d feat/用户登录
git push origin --delete feat/用户登录    # 若推过远程
git worktree prune
```

Orca 管理的 worktree 优先用 `orca worktree rm` 删除，避免留下孤儿目录。

清理检查：`git worktree list` 和 `git branch -a` 不应残留已合并的 `feat/*`。

## 9. 提交信息规范

沿用仓库现有风格：`<type>(<scope>): <中文描述>`。

| type | 用途 |
| --- | --- |
| `feat` | 新功能 |
| `fix` | 修 bug |
| `docs` | 文档、规则文件 |
| `refactor` | 重构，不改行为 |
| `test` | 测试 |
| `chore` | 构建、依赖、脚手架 |

示例：

```text
feat(frontend): 新增登录页
feat(backend): 新增登录接口
feat(用户登录): 前后端联调登录流程
docs: 更新单主线分支规则
```

- scope 用 `frontend` / `backend` / 功能点名，中文描述写清做了什么。
- 一个提交只做一件事；前后端同一功能点的改动可以放一个提交，用功能点名做 scope。
- 不要提交 `node_modules/`、`dist/`、`.venv/`、`.env`、运行日志等生成物或本地配置。

## 10. 规则文件与文档放置

- 前端专属规则写在 `frontend/AGENTS.md`，后端专属规则写在 `backend/AGENTS.md`，都在 `master` 上维护。
- **禁止在 feat 分支新增根目录 `AGENTS.md`**：根目录规则文件只在 master 维护，功能点分支只改自己子目录下的规则文件。
- 文档类改动（CONTRIBUTING.md、AGENTS.md）用 `docs:` 提交。

## 11. 快速检查表

开新功能点前：

- [ ] 从最新 `master` 切出 `feat/<功能点>`？
- [ ] 子 worktree 放在 `D:\lixingjun\临时\work-maxtech\feat-<功能点>`（主 checkout 之外）？
- [ ] 当前活跃功能点 worktree 是否已到 2–3 个？

合回 master 前：

- [ ] `pnpm lint` / `pnpm build` 通过（前端）
- [ ] `uv run pytest` 通过（后端）
- [ ] `/api/health` 返回 `{"status":"ok"}`
- [ ] 提交信息符合 `<type>(<scope>): 中文描述`
- [ ] `master` 已 push
- [ ] 子 worktree 与 `feat/*` 分支已清理
