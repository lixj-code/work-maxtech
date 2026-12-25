# MaxTech 前端

MaxTech 项目前端，位于仓库 `frontend/` 子目录。W1-B 完成前端框架骨架：React Router 路由、应用布局、应用总览、单应用页占位、运行记录/设置占位、API 层与契约类型。

技术栈：Vite + React + TypeScript + React Router 8 + TanStack React Query + zod + Tailwind CSS v4 + shadcn/ui + lucide-react。代码规范使用 ESLint + Prettier，包管理器为 pnpm。

## 环境要求

- Node.js >= 20（当前在 Node v26 下验证）
- pnpm（当前在 pnpm 12 下验证）

## 快速开始

```bash
cd frontend
pnpm install
pnpm dev
```

开发服务器默认运行在 <http://localhost:5173>。

后端未启动时无需额外配置：API 请求失败后会自动回退到内置 mock 数据，页面右上角显示「Mock 数据」角标。也可通过 `VITE_USE_MOCK=true` 强制使用 mock。

## 常用命令

| 命令                | 说明                                           |
| ------------------- | ---------------------------------------------- |
| `pnpm install`      | 安装依赖                                       |
| `pnpm dev`          | 启动开发服务器（默认 5173 端口）               |
| `pnpm build`        | 类型检查（`tsc -b`）+ 生产构建，输出到 `dist/` |
| `pnpm preview`      | 本地预览生产构建结果                           |
| `pnpm lint`         | ESLint 检查（`eslint .`）                      |
| `pnpm lint:fix`     | ESLint 自动修复                                |
| `pnpm format`       | Prettier 格式化全部文件                        |
| `pnpm format:check` | 检查格式是否符合 Prettier 规范                 |

## 环境变量

复制 `.env.example` 为 `.env.local`（已被 git 忽略）后按需修改：

```bash
cp .env.example .env.local
```

| 变量            | 默认值  | 说明                                                                      |
| --------------- | ------- | ------------------------------------------------------------------------- |
| `VITE_API_BASE` | `/api`  | 前端请求的 API 基础路径，`src/api/client.ts` 读取；生产环境可设为完整地址 |
| `VITE_USE_MOCK` | `false` | 设为 `true` 时强制使用 `src/api/mock.ts`，不请求后端                      |

## 对接后端与代理

后端为 FastAPI（`backend/` 子目录），默认监听 <http://127.0.0.1:8000>，契约 v1 的所有接口都挂在 `/api` 下。

`vite.config.ts` 已配置代理：

```ts
server: {
  port: 5173,
  proxy: {
    '/api': {
      target: 'http://127.0.0.1:8000',
      changeOrigin: true,
    },
  },
}
```

代理**不做 rewrite**，`/api/*` 会原样转发到 `http://127.0.0.1:8000/api/*`。例如前端请求 `GET /api/health`，实际访问后端 `GET http://127.0.0.1:8000/api/health`。验收时可在启动后端与 `pnpm dev` 后执行：

```bash
curl -i http://127.0.0.1:5173/api/health
```

应返回后端 JSON，而不是 Vite 的 HTML 或 404。

> 注意：`frontend/AGENTS.md` 中仍保留旧描述「代理到 8000 并去掉前缀」，与本任务契约 v1（保留 `/api` 前缀）冲突，实际以 `vite.config.ts` 与后端路由为准。

## API 层

```text
src/api/
├─ client.ts   # fetch 封装：baseURL、X-Tool-Web 头、统一错误文案、JSON 序列化
├─ types.ts    # 契约 v1 的 zod schema 与推导类型
├─ apps.ts     # getApps / getApp / getConfig / getHealth，含 mock 回退
├─ mock.ts     # relation_table、three_in_one 两个应用的真实 spec 手抄数据
├─ source.ts   # 记录数据来源，驱动「Mock 数据」角标
└─ index.ts    # 统一导出
```

### 契约类型与校验

采用 **zod 运行时校验 + `z.infer` 推导类型**（未单独维护手写 interface）。`types.ts` 定义 `AppSpec`、`SlotSpec`、`StageSpec`、`OutputSpec`、`SourceSpec`、`RunActionSpec`、`Health`、`AppConfig` 等 schema，与后端契约 v1 字段一一对应。

- 统一使用 `z.looseObject`，后端额外返回的兼容字段（如 `docs.guide_status`、`typical`、`health.uptime_sec`）不会导致校验失败。
- 真实 `/api` 响应先过 schema；网络不可达、非 2xx 或 schema 校验失败时，`apps.ts` 自动回退 mock，并点亮角标。
- `AppConfig.workspace` 兼容字符串与对象两种形态，由 `resolveWorkspaceRoot()` 统一取根目录。

### client.ts

- `baseURL` 读取 `import.meta.env.VITE_API_BASE`，未配置默认 `/api`。
- 所有请求自动带 `X-Tool-Web: 1`（GET 也带，后端会忽略多余的头；写操作后端会校验该头）。
- 错误文案沿用老前端 `api.js` 口径：优先取响应体 `error.message`，否则为 `请求失败 (状态码)`；网络失败为 `无法连接后端服务，请确认服务已启动`。
- 导出 `api.get/post/put/patch/delete`，支持 `query` 查询参数与 JSON/FormData/URLSearchParams 请求体。

### React Query 用法

`main.tsx` 中创建 `QueryClient` 并通过 `QueryClientProvider` 注入，默认配置：`staleTime: 30_000`、`refetchOnWindowFocus: false`、`retry: 1`。

`src/hooks/queries.ts` 提供页面使用的 hooks，组件内不直接调用 `fetch`：

```ts
const { data: apps } = useApps() // queryKey: ['apps']
const { data: app } = useApp(id) // queryKey: ['app', id]
const { data: config } = useConfig() // queryKey: ['config']
const { data: health } = useHealth() // queryKey: ['health']
```

### mock 与真实数据切换

- 真实数据：`.env.local` 中 `VITE_USE_MOCK=false`（默认），请求 `/api/*`。
- 强制 mock：`VITE_USE_MOCK=true`，不发起网络请求，直接使用 `src/api/mock.ts`。
- 自动回退：后端不可达、接口返回非 2xx 或响应不符合契约时自动回退 mock。
- 当前 mock 包含 `relation_table`、`three_in_one` 两个应用（从老项目真实 spec 手抄）以及 mock config/health。
- 页面右上角（顶栏）有「Mock 数据」角标，表示当前数据来自 mock。

## 路由与页面

路由定义在 `src/App.tsx`（使用 `react-router` 8 的 `createBrowserRouter` + `RouterProvider`），所有页面套在 `AppLayout` 下：

| 路径        | 页面         | 说明                                                                           |
| ----------- | ------------ | ------------------------------------------------------------------------------ |
| `/`         | 应用总览     | 按 category 分组的应用卡片网格；右侧「工作目录」卡读取 `getConfig().workspace` |
| `/apps/:id` | 单应用页占位 | 面包屑、说明区、流程权重条、四个页签占位（数据准备 / 开始处理 / 产物 / 文档）  |
| `/runs`     | 运行记录占位 | 空状态与说明文案                                                               |
| `/settings` | 设置占位     | 空状态与说明文案                                                               |
| `*`         | 404 页       | 未匹配路由                                                                     |

页面数据全部来自 `useApps/useApp/useConfig`（真实 `/api` 或 mock），组件内不硬编码应用列表。

说明：

- 应用总览卡片的「页签数」沿用老前端口径，按 `data_sources.length` 计算。
- 下载型应用（`template === 'download'`）卡片输入目录位置显示「外部采集」。
- 单应用页本波仅骨架，真实交互属于 W2（F4）。

## 布局与样式约定

- `AppLayout`：左侧栏（按 category 分组、可折叠、当前项高亮、显示应用图标）+ 顶栏面包屑（应用名与 tagline，单行截断）。
- 主区栅格 `minmax(0, 1fr) 420px`，宽度 `<1180px` 时降为单列（见 `src/index.css` 的 `.content-grid`）。
- 字号 token 沿用老前端约定：`2xs` 12 / `xs` 12.5 / `sm` 13.5 / `base` 14.5 / `lg` 17（Tailwind v4 `@theme` 中定义）。
- 主题色、语义色变量在 `src/index.css` 中维护，组件配置见 `components.json`。

## 目录结构

```text
frontend/
├─ public/                 # 静态资源（favicon 等）
├─ src/
│  ├─ api/                 # fetch 封装、契约类型、mock、数据来源
│  ├─ components/
│  │  ├─ layout/           # AppLayout / Sidebar / Topbar
│  │  ├─ AppIcon.tsx       # 应用图标
│  │  ├─ InlineText.tsx    # 行内富文本渲染
│  │  ├─ MockBadge.tsx     # 「Mock 数据」角标
│  │  └─ ui/               # shadcn/ui 生成的组件
│  ├─ hooks/
│  │  └─ queries.ts        # React Query hooks
│  ├─ lib/                 # apps.ts / format.ts / utils.ts
│  ├─ pages/               # Overview / AppPage / Runs / Settings / NotFound
│  ├─ App.tsx              # 路由配置与 RouterProvider
│  ├─ main.tsx             # 应用入口（QueryClientProvider）
│  ├─ index.css            # Tailwind 入口、主题变量、栅格与字号 token
│  └─ vite-env.d.ts        # 环境变量类型声明
├─ .env.example            # 环境变量示例
├─ components.json         # shadcn/ui 配置
├─ eslint.config.js        # ESLint 扁平配置
├─ .prettierrc.json        # Prettier 配置
├─ vite.config.ts          # Vite 配置（别名 @、/api 代理）
└─ tsconfig*.json          # TypeScript 配置
```

路径别名：`@/*` 指向 `src/*`（已在 `vite.config.ts` 与 `tsconfig*.json` 中配置）。

## 添加 shadcn/ui 组件

组件由 shadcn CLI 按需生成到 `src/components/ui/`，例如：

```bash
pnpm dlx shadcn@latest add <component>
# 例如：
pnpm dlx shadcn@latest add button
pnpm dlx shadcn@latest add dialog
```

图标使用 [lucide-react](https://lucide.dev/)：

```tsx
import { Rocket } from 'lucide-react'
```
