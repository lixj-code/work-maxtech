# 贡献指南：分支策略与 worktree 规则

本仓库是单仓多目录结构：前端在 `frontend/`，后端在 `backend/`，前后端在同一个 Git 仓库里。
远程地址：`origin = git@github.com:lixj-code/work-maxtech.git`。

本文约定日常开发怎么切分支、worktree 放哪里、怎么合回去、合之前要验证什么。
所有规则以本文件为准，前端/后端的子目录规则见 `frontend/AGENTS.md` 与 `backend/AGENTS.md`。

## 1. 分支模型

| 分支 | 角色 | 谁能提交 | 生命周期 |
| --- | --- | --- | --- |
| `master` | 集成分支/主线，只收前后端已联调、能跑通的代码 | 不直接开发，只在里程碑由总监合并 | 长驻 |
| `lixj-code/前端` | 前端集成分支，对应前端 worktree | 前端功能点合回这里 | 长驻 |
| `lixj-code/后端` | 后端集成分支，对应后端 worktree | 后端功能点合回这里 | 长驻 |
| `feat/<功能点>` | 从对应集成分支切出的短命功能分支 | 一个功能点一个 worktree | 合回集成分支后删除 |

要点：

- `master` 是唯一对外可运行的主线，任何时刻都应该是「前后端联调通过」的状态。
- `lixj-code/前端`、`lixj-code/后端` 是两个长驻 worktree，日常开发的功能点最终都合回这两个分支。
- `feat/*` 是短命分支，功能点做完合回集成分支后，分支和对应 worktree 一起删除。

## 2. 命名规则

- 功能分支：`feat/<功能点>`，例如 `feat/用户登录`、`feat/health-dashboard`。一个功能点一个分支，名字描述「做什么」，不描述「改了哪些文件」。
- worktree 目录名与分支后缀保持一致，方便对照。
- 集成分支名固定为 `lixj-code/前端`、`lixj-code/后端`，不要另起前端/后端的集成分支。
- 分支里出现临时调试、试验性质的分支不要推远程，用完直接删。

## 3. worktree 放置与命名

当前 worktree 布局：

| 用途 | 路径 | 分支 | 代码目录 |
| --- | --- | --- | --- |
| 主 worktree（主线） | `D:\lixingjun\work-maxtech` | `master` | 仓库根（文档） |
| 前端集成分支 | `D:\lixingjun\临时\work-maxtech\前端` | `lixj-code/前端` | `frontend/` |
| 后端集成分支 | `D:\lixingjun\临时\work-maxtech\后端` | `lixj-code/后端` | `backend/` |

功能点 worktree 的放置规则：

- 前端功能点的子 worktree 挂在前端 worktree 下，例如 `D:\lixingjun\临时\work-maxtech\前端\feat-用户登录`。
- 后端功能点的子 worktree 挂在后端 worktree 下，例如 `D:\lixingjun\临时\work-maxtech\后端\feat-用户登录`。
- 一个功能点若同时改前后端，只建**一个**子 worktree，放在功能点所属的主责集成分支下（默认前端 worktree 下），在同一个 worktree 里同时改 `frontend/` 和 `backend/`。
- 子 worktree 目录名用 `feat-<功能点>`，不要用 `worktree-1`、`tmp` 这类无意义名字。

创建方式（在对应集成分支 worktree 目录里执行）：

```powershell
# 前端功能点（在前端 worktree 目录里执行）
cd D:\lixingjun\临时\work-maxtech\前端
git pull
git worktree add feat-用户登录 -b feat/用户登录

# 后端功能点（在后端 worktree 目录里执行）
cd D:\lixingjun\临时\work-maxtech\后端
git pull
git worktree add feat-用户登录 -b feat/用户登录
```

Orca 里创建子 worktree 时，把父 worktree 指定为对应的集成分支 worktree，Orca 会把子 worktree 记录为它的子节点，便于追踪和清理：

```powershell
orca worktree create --name feat-用户登录 --base-branch lixj-code/前端 --parent-worktree "path:D:/lixingjun/临时/work-maxtech/前端"
```

> 子 worktree 嵌在集成分支 worktree 目录里，会让父目录的 `git status` 多出一条未跟踪的 `feat-xxx/`。两个集成分支各自带了忽略规则（见第 10 节），父 worktree 的 `git status` 应保持干净。

## 4. 一个功能点一个 worktree

- 按**功能点**拆分 worktree，不按文件、不按前后端拆分。
- 同一个功能点的前后端改动、数据库变更、接口契约调整都放在同一个子 worktree 里，一次提交、一次验证、一次合回。
- 一个 worktree 只服务一个功能点，不要在同一 worktree 里混做多个不相关功能，避免回滚粒度变粗。
- 同时活跃的功能点 worktree 控制在 **2–3 个**。超过这个数量说明拆分粒度过细或在并行推进太多事，先收敛再开新的。

## 5. 硬约束：前后端同点同 worktree

单仓（frontend/ + backend/ 同一个 repo）下，一个功能点只要同时改前后端，就必须：

1. 只开一个子 worktree；
2. 在同一个 worktree 里同时改 `frontend/` 和 `backend/`；
3. 一次提交把两边一起提交；
4. 合回时也一起合回，不允许「前端先合、后端后合」地拆成两个 PR 或两次合并。

**为什么**：前后端接口契约是一个整体，拆成两个 worktree 会出现「一半新一半旧」的中间态，任何一侧单独合回集成分支都会让该分支跑不起来。

## 6. 合并流程：feat -> 集成分支 -> master

日常：功能点从集成分支切出，合回集成分支。

```powershell
# 1. 在功能点 worktree 里开发、验证、提交
cd D:\lixingjun\临时\work-maxtech\前端\feat-用户登录
git status                     # 确认当前在 feat/用户登录 分支上
git add frontend backend       # 只提交本次功能点的改动
git commit -m "feat(用户登录): 新增登录页与登录接口"

# 2. 切回集成分支并同步
cd D:\lixingjun\临时\work-maxtech\前端
git pull

# 3. 合回集成分支（优先 --no-ff，保留功能点合并痕迹）
git merge --no-ff feat/用户登录

# 4. 合完立即提交并推送集成分支
git push origin lixj-code/前端
```

里程碑：集成分支合 master（只由总监发起）。

```powershell
cd D:\lixingjun\work-maxtech
git pull
git merge --no-ff lixj-code/前端
git merge --no-ff lixj-code/后端
# 合 master 前必须跑前后端联调（见第 7 节），联调通过后再推送
git push origin master
```

规则：

- 只在里程碑（一组功能点完成、可对外演示）时合 master，不要每个功能点都往 master 合。
- 合 master 前必须跑完第 7 节的前端、后端、联调三项验证。
- 不允许把 master 直接合回 feat 分支，也不允许在 feat 分支上直接推 master。

## 7. 验证清单（合回集成分支前必做）

### 前端

```powershell
cd frontend
pnpm install          # 依赖有变化时执行
pnpm build            # 类型检查（tsc -b）+ 生产构建，必须通过
pnpm lint             # 必要时执行，不允许留新的 lint 错误
```

### 后端

```powershell
cd backend
uv sync               # 依赖有变化时执行
uv run pytest         # 现有测试：tests/test_health.py
uv run ruff check .   # 代码检查
```

### 联调

```powershell
# 终端 1：起后端（8000）
cd backend
uv run uvicorn maxtech_backend.main:app --reload

# 终端 2：起前端（5173）
cd frontend
pnpm dev
```

浏览器或命令行访问 `http://localhost:5173/api/health`，应返回 `{"status":"ok"}`。
Vite 已配置 `/api` 代理：`/api/health` 会转发到后端 `http://localhost:8000/health`（去掉 `/api` 前缀）。

三项都通过才算「功能点可合回」。任何一项失败都不允许合并。

## 8. 节奏与同步

- 功能点合回集成分支前，必须通过第 7 节验证。
- 集成分支每次合并后，立刻 `commit` 并 `push`，保证远程集成分支与本地一致。
- 每隔一两天，把两个集成分支各自 rebase/merge 一次 `master`，减少后续大合并的冲突面。
- 合 master 前跑一次前后端联调，确认主线状态可运行。

集成分支同步 master 的写法（在集成分支 worktree 里执行）：

```powershell
git fetch origin
git merge origin/master        # 或 git rebase origin/master；rebase 后必须重新跑验证
git push origin lixj-code/前端
```

## 9. 分支与 worktree 清理

功能点合回集成分支后，删除分支和 worktree：

```powershell
# 在集成分支 worktree 目录里执行
git worktree remove feat-用户登录
git branch -d feat/用户登录
git push origin --delete feat/用户登录    # 如果推过远程
git worktree prune                        # 清理失效的 worktree 记录
```

Orca 管理的 worktree 用 `orca worktree rm` 删除，避免留下孤儿目录：

```powershell
orca worktree rm --worktree "path:D:/lixingjun/临时/work-maxtech/前端/feat-用户登录" --delete-branch
```

清理检查：

- `git worktree list` 里不应残留已合并的功能点 worktree。
- `git branch -a` 里不应残留已合并的 `feat/*`。
- 删除 worktree 前确认改动已合回集成分支，`git status` 干净。

## 10. 子 worktree 目录的忽略规则

子 worktree 放在集成分支 worktree 目录下时，Git 会把整个子目录当作未跟踪内容，导致集成分支 worktree 的 `git status` 一直不干净。两个集成分支的根目录都带同一段忽略规则（内容一致，合 master 时不会冲突）：

```gitignore
# Orca/Git 功能点子 worktree（目录名约定 feat-<功能点>）
feat-*/
```

注意：

- 只忽略 `feat-*/` 这种约定的功能点目录，不要写 `*/` 把其它目录一起忽略。
- 业务代码目录 `frontend/`、`backend/` 不受影响。
- 如果你给子 worktree 起了别的目录名前缀，需要同步补一条忽略规则，并保持两个集成分支内容一致。
- 该忽略规则不能替代删除：功能点完成后仍要按第 9 节删除 worktree。

## 11. 冲突与 rebase 纪律

- **不改写已推送的历史**：`lixj-code/前端`、`lixj-code/后端`、`master` 上已推送的提交不做 `rebase`、不 `force push`。只有自己本地、未推送的 feat 分支可以 rebase。
- 功能点从集成分支切出后，尽量在合回前先 `git merge lixj-code/前端`（或后端）把集成分支的最新改动合进来，解决冲突后再合回，减少集成分支上的冲突。
- 冲突处理原则：先理解两边意图，再决定保留谁；不要用 `--ours` / `--theirs` 无脑丢弃一整侧改动。
- 前后端契约冲突（字段名、状态码、路径不一致）必须在同一个 worktree 里一起改，不允许只改一侧。
- 前端集成分支与后端集成分支同时改了公共文件时，冲突在合 master 阶段由总监统一解决。
- 合并/rebase 后必须重新跑第 7 节验证，不能沿用合并前的结论。

## 12. 提交信息规范

沿用仓库现有风格：`<type>(<scope>): <中文描述>`。

| type | 用途 |
| --- | --- |
| `feat` | 新功能 |
| `fix` | 修 bug |
| `docs` | 文档、规则文件 |
| `refactor` | 重构，不改行为 |
| `chore` | 构建、依赖、脚手架 |

示例：

```text
feat(frontend): 新增登录页
feat(backend): 新增登录接口
feat(用户登录): 前后端联调登录流程
docs: 新增分支策略与 worktree 规则
```

- scope 用 `frontend` / `backend` / 功能点名，中文描述写清做了什么。
- 一个提交只做一件事；前后端同一功能点的改动可以放一个提交，用功能点名做 scope。
- 不要提交 `node_modules/`、`dist/`、`.venv/`、`.env` 等生成物或本地配置。

## 13. 规则文件与文档放置

- 前端专属规则写在 `frontend/AGENTS.md`，随 `lixj-code/前端` 提交。
- 后端专属规则写在 `backend/AGENTS.md`，随 `lixj-code/后端` 提交。
- 仓库根目录的 `AGENTS.md` 只由 `master` 持有，只放前后端通用约定，并指向 `frontend/AGENTS.md` 与 `backend/AGENTS.md`。
- **禁止在 feat 分支新增根目录 `AGENTS.md`**：根目录规则文件只在 master 维护，功能点分支只改自己子目录下的规则文件。
- 子目录规则文件的作用域只覆盖其所在目录树；子 worktree 从集成分支切出后，`frontend/AGENTS.md`、`backend/AGENTS.md` 自动在各自子目录内生效。
- 文档类改动（CONTRIBUTING.md、AGENTS.md）用 `docs:` 提交，不夹带业务代码。

## 14. 明确不采用的做法

**不采用「每个功能点先同步 master 再拉」的做法。** 功能点一律从对应集成分支（`lixj-code/前端` / `lixj-code/后端`）切出，不从 master 切。

理由：

1. **master 成为并发写点**：每个功能点都去同步 master，master 变成所有人的汇聚点，冲突和推送竞争集中在一处。
2. **中间态不可运行**：功能点从 master 切出时，master 未必包含另一侧尚未合入的契约，单独切出容易出现前后端契约不一致。
3. **回滚粒度粗**：以 master 为基线的功能点一旦需要回滚，影响面是整条主线，而不是单个功能点。
4. **前后端契约一半新一半旧**：从 master 切出的前端功能点看不到后端集成分支上的新契约，反之亦然，联调时必然出现新旧接口混用。

## 15. 快速检查表

开新功能点前：

- [ ] 属于前端、后端还是前后端都有？
- [ ] 从正确的集成分支切出，子 worktree 放在对应集成分支 worktree 下？
- [ ] 当前活跃功能点 worktree 是否已到 2–3 个？

合回前：

- [ ] `pnpm build` 通过（前端）
- [ ] `uv run pytest` 通过（后端）
- [ ] `/api/health` 返回 `{"status":"ok"}`
- [ ] 提交信息符合 `<type>(<scope>): 中文描述`
- [ ] 集成分支已 `push`
- [ ] 子 worktree 与 `feat/*` 分支已清理
