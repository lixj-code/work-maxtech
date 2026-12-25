# MaxTech 前端

MaxTech 项目前端，位于仓库 `frontend/` 子目录。

技术栈：Vite + React + TypeScript + React Router + Tailwind CSS v4 + shadcn/ui + lucide-react，代码规范使用 ESLint + Prettier，包管理器为 pnpm。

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

| 变量                | 默认值 | 说明                                                    |
| ------------------- | ------ | ------------------------------------------------------- |
| `VITE_API_BASE_URL` | `/api` | 前端请求的 API 基础路径，`src/api/client.ts` 读取该变量 |

## 对接后端

后端为 FastAPI（`backend/` 子目录），本地启动命令：

```bash
uv run uvicorn maxtech_backend.main:app --reload
```

后端默认监听 <http://localhost:8000>，健康检查接口为 `GET /health`。

开发环境联调方式：

1. 启动后端（8000 端口）和前端（`pnpm dev`，5173 端口）。
2. `vite.config.ts` 中已配置代理：所有 `/api` 开头的请求转发到 `http://localhost:8000`，并去掉 `/api` 前缀。
   例如前端请求 `GET /api/health`，实际访问的是后端 `GET http://localhost:8000/health`。
3. 代码中统一通过 `src/api` 调用后端：

```ts
import { getHealth } from '@/api'

const data = await getHealth() // GET /api/health -> 后端 /health
```

`src/api/client.ts` 提供 `request` 与 `api.get/post/put/patch/delete` 封装，会拼接 `VITE_API_BASE_URL`、序列化 JSON 请求体，并在非 2xx 响应时抛出 `ApiError`。

如果前端与后端不同源部署（例如生产环境通过 Nginx 反向代理），把 `VITE_API_BASE_URL` 设为实际的基础路径或完整地址即可。

## 目录结构

```text
frontend/
├─ public/                 # 静态资源（favicon 等）
├─ src/
│  ├─ api/                 # fetch 封装（client.ts、health.ts、index.ts）
│  ├─ components/          # 业务/通用组件
│  │  └─ ui/               # shadcn/ui 生成的组件
│  ├─ lib/
│  │  └─ utils.ts          # cn() 等工具函数
│  ├─ pages/
│  │  └─ Home.tsx          # 首页（路由 /）
│  ├─ App.tsx              # 路由配置与 RouterProvider
│  ├─ main.tsx             # 应用入口
│  ├─ index.css            # Tailwind 入口与 shadcn 主题变量
│  └─ vite-env.d.ts        # 环境变量类型声明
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

主题色与圆角等设计变量在 `src/index.css` 的 `:root` 与 `.dark` 中维护，组件配置见 `components.json`。
