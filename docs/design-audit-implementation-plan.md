# 实施方案（第一阶段审计 → 第二阶段实现）

> 配套文档：`frontend/DESIGN.md`（规范）、`docs/design-audit-2026-12-29.md`（问题清单与截图证据）。
> 本阶段只交付规范、审计与计划，**未修改任何页面/样式代码**。下一阶段实现 worker 按下列顺序执行，每批完成后 `pnpm build` + `pnpm lint` 并截图对照。
>
> **并发提醒**：另一个 worker 正在改 `AppPage.tsx`，实现阶段开工前先确认其改动已合入并拉取最新 `master`/当前分支，避免覆盖；`AppPage.tsx` 的改动建议放在该 worker 完成后单独一批。

---

## 批次 0：全局 token 与基础组件（风险低，收益最大，先做）

| 文件 | 改什么 | 对应问题 | 预计风险 |
| --- | --- | --- | --- |
| `frontend/src/index.css` | `--primary: #0071e3`、`--primary-foreground: #fff`；收敛 `--radius-*` 到 16/12/8 语义；补充 `.surface-card` 作为唯一卡片阴影；移除 `.app-icon-tile` 渐变与蓝色阴影（保留纯蓝纯色仅给品牌 Logo） | P0-2、P0-5、P1-2 | **中**：`:root` 的 oklch 变量同时被 shadcn ui 组件使用，改 `--primary` 后所有 `bg-primary` 一起变蓝，需全页截图确认无残留黑色按钮；不要改 `--color-*` 语义 token 名称 |
| `frontend/src/components/ui/button.tsx` | `default` 改 `hover:bg-brand/90`；`sm` 字号从 `text-[0.8rem]`（12.8px）改 `text-xs`；`outline` 默认边框改 `border-line`；移除 `transition-all`（改 `transition-colors`），保留 `active:translate-y-px` | P0-2、P0-5、P1-8 | 低：需检查所有 `<Button>` 调用处是否依赖 `sm` 的旧字号 |
| `frontend/src/components/ui/input.tsx` | 高度 `h-8` → `h-9`，`border-input` → `border-line`，`rounded-lg` 保持 8px，聚焦 `focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-brand/25` | §5.4、P0-5 | 低：输入框变高 4px，检查 Settings/RunPanel/SlotField 行内对齐 |
| `frontend/src/components/InlineText.tsx` | `text-[0.92em]` → `text-xs`；修复连续 `**` 文本解析（先核对后端文案） | P0-5、P2-2 | 低 |
| `frontend/src/components/HintBadge.tsx` | 热区 `size-4` → `size-6`，图标 `size-3.5`，hover 加 `bg-canvas` | P2-5 | 低：热区变大可能影响密集标题行间距，截图核对 |
| `frontend/src/components/RunStatusBadge.tsx` | 边框统一 `border-hairline`/语义色 25%，圆角 `rounded-full`，运行中才 `animate-pulse` | §5.3 | 低 |

**验收**：`/apps/relation_table`、`/runs`、`/settings` 三页在 1440×900 截图对照，主按钮唯一蓝、无 12.8px 字号、无黑色主按钮。

---

## 批次 1：布局壳与全局导航（风险低）

| 文件 | 改什么 | 对应问题 | 预计风险 |
| --- | --- | --- | --- |
| `frontend/src/components/layout/Topbar.tsx` | 删除 `Crumb.tagline` 与渲染；右侧状态胶囊空闲时只显示「并发上限 N」，有运行/排队时显示计数，全部 `tabular-nums` | P1-1 | 低：仅展示层，不涉及路由 |
| `frontend/src/components/layout/Sidebar.tsx` | 导航项图标砖去 `app-icon-tile`，改 `bg-canvas text-ink-2 border border-hairline`；选中项图标 `bg-brand-soft text-brand`；仅保留左上角 Logo 蓝色 | P1-2 | 低：需保留折叠态 `collapsed` 布局与 `aria-label` |
| `frontend/src/components/layout/AppLayout.tsx` | 保持 `max-w-[1440px]` 与 `px-4 py-5 sm:px-6 lg:px-8 lg:py-7` 不变（已符合规范） | — | 无 |

**验收**：侧栏不再抢主内容视觉权重；顶栏与页头无重复副标题。

---

## 批次 2：领星 ERP 导出页去营销化（风险中，改动面大，单独一批）

| 文件 | 改什么 | 对应问题 | 预计风险 |
| --- | --- | --- | --- |
| `frontend/src/components/lingxing/lingxing-workbench.css` | 全量收敛：`.lx-hero` 去深蓝渐变/网格/同心圆伪元素/重阴影，改白底或 `brand-soft` + 16px 圆角；`.lx-hero-title` 36px → 26px；`.lx-panel` 16px 圆角 + 单层 `.surface-card` 阴影；`.lx-group-card` 去彩色 `--lx-group-color` 描边与投影，改 `border-hairline` + 选中 `border-brand bg-brand-soft/40`；`.lx-launch-action` 去渐变与蓝色发光，改 `var(--color-brand)`；所有 11/11.5/12.8/15.5/25/34/36px 字号收敛到 DESIGN.md §3.1；圆角收敛到 16/12/8/999px；删除所有自定义 `box-shadow` | P0-1、P0-5、P1-3、P1-8 | **中高**：CSS 约 1000+ 行、变量被 TSX 内联 `--lx-group-*` 引用；建议保留 class 名与 DOM 结构，只替换样式声明，逐段截图验证；不要动业务逻辑与 `data-*` 属性 |
| `frontend/src/components/lingxing/LingxingDownloadWorkbench.tsx` | `GROUPS` 的 `color` 字段保留在数据里但不再注入彩色样式（或统一为 `var(--color-brand)`）；检查内联 `style` 中的颜色与字号，按 CSS 收敛 | P0-1 | 中：改动 `GROUPS` 数据结构会影响 manifest dot 等，建议只改 CSS 变量映射，不动数组 |

**验收**：`/apps/lingxing_download` 1440×900 与 1280×800 截图，视觉上与其他页面同属一个系统，且保留「左分组 + 右执行清单 + 底部运行方式」独立工作流。

---

## 批次 3：AppPage 统一布局与组件一致性（风险中，等另一 worker 完成）

| 文件 | 改什么 | 对应问题 | 预计风险 |
| --- | --- | --- | --- |
| `frontend/src/pages/AppPage.tsx` | ① 删除 `SOURCE_BADGE_PALETTES` / `sourceBadgeClass` 6 色彩虹，分类徽标统一中性；② `isUnifiedLayout` 分支合并为全应用单栏纵向流，非统一分类也去掉右侧超长文档双栏；③ 页头去 tagline、`p-5 sm:p-6` → `px-5 py-4 items-center`；④ `AppPageSkeleton` 改单栏结构化骨架；⑤ `StageFlow` 去阴影与权重胶囊，权重改普通 `text-2xs text-ink-3 tabular-nums`；⑥ 本地扫描表格分组首行显示、行高 `py-2.5`、数值列 `.mono tabular-nums`、正常行不刷 16 连绿 ✓；⑦ `sales_comparison` 工作目录两个绿色徽标合并为一个；⑧ 「使用说明」「说明文档」折叠卡片头部统一 `text-base font-semibold`，文档默认折叠或限高 | P0-3/4/5/6/7、P1-1/3/4/5/6/7 | **中高**：文件 1924 行且另一 worker 正在改；务必先合并/同步其改动，按 ①→⑧ 逐项小步提交；`isSalesComparison` 与 `isDownloadTemplate` 分支逻辑不要动，只调整外层布局与样式类 |
| `frontend/src/components/MarkdownView.tsx` | 标题/正文收敛到 `text-base font-semibold` / `text-sm leading-6`；代码块与引用块去 12px 大圆角与多重底色；表格表头 `text-xs` | P1-7、P2-2 | 低 |

**验收**：`/apps/relation_table`、`/apps/three_in_one`、`/apps/sales_comparison_jijia`、`/apps/fba_inventory_health_report` 四页全页截图，无双栏失衡、无彩虹徽标、无 11/12.42px 字号。

---

## 批次 4：Runs / Settings 与状态组件收尾（风险低）

| 文件 | 改什么 | 对应问题 | 预计风险 |
| --- | --- | --- | --- |
| `frontend/src/pages/Runs.tsx` | H1 `28px` → `26px`；0 项筛选胶囊弱化；列表项信息密度收敛；详情区空/错误/加载态按 DESIGN.md §5.7 统一 | P1-3、P2-1/4 | 低 |
| `frontend/src/pages/Settings.tsx` | H1 `28px` → `26px`；并发数 4 个 48px 方块改分段控件（`inline-flex rounded-lg bg-canvas p-0.5` + `h-8` 选项）；「切换」改标准 `h-9 rounded-lg bg-brand` 主按钮；错误提示条按 §5.8 | P0-2、P1-3/9 | 低 |
| `frontend/src/pages/NotFound.tsx` | 复用空状态/错误态样式与统一按钮 | P2-4 | 低 |
| `frontend/src/components/MockBadge.tsx` | 保持 `warn-soft` 胶囊，字号 `text-2xs`，圆角 `rounded-full` | §5.3 | 低 |

---

## 全局验证清单（第二阶段结束时）

1. `cd frontend && pnpm build`（`tsc -b + vite build`）必须通过；`pnpm lint` 不允许新增错误（见 `frontend/AGENTS.md`）。
2. 用 Playwright 重跑 `docs/design-audit/before/` 与 `docs/design-audit/after/` 对应的 6 个主页面 + 1440×900 / 1280×800，`scrollWidth === clientWidth`，无横向溢出。
3. DOM 抽检：页面 H1 全站 26px；圆角仅 16/12/8/10（侧栏图标砖）/999px；阴影仅 `.surface-card` 一层；无 11 / 11.5 / 12.42 / 12.8 / 15.5 / 28 / 36px 字号。
4. 用 `frontend/DESIGN.md` §8 落地验收清单逐条打勾。
