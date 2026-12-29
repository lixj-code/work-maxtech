# 美感审计报告 · 2026-12-29（work-maxtech 前端）

## 0. 审计方法与证据说明

- **不是读代码猜**：用 Playwright（Chrome channel，1440×900 与 1280×800）直接访问本地运行中的 `http://localhost:5173`（后端 `8000` 健康），对 6 个指定页面 + 4 个补充页面截图，并读取真实 DOM 的 computed style、圆角/字号/背景分布、悬停态与预检交互态。
- **截图目录**：`docs/design-audit/before/`（整改前，23 张 WebP，约 1.8MB；另有 9 个 DOM 实测 JSON 供核对数值）；整改后截图见 `docs/design-audit/after/`。下文所有截图文件名均指 `before/` 目录下的 `*.webp`。
- **规范依据**：`frontend/DESIGN.md`（基于 Google Stitch `taste-design` skill 收敛到内部数据工具）。
- **统计**：**P0 = 7 条，P1 = 9 条，P2 = 5 条，共 21 条**。

### 最扎眼的 5 个问题（先看这五条）

1. **P0-1 领星导出页是另一套设计系统**：深蓝三色渐变 Hero + 网格/同心圆装饰 + 22px 圆角 + 36px 标题 + 多色分组 + 渐变发光按钮，与全站「简洁、单一主强调色」完全割裂（`lingxing_download_1440.webp`）。
2. **P0-2 同页黑/蓝双主按钮**：`ui/button.tsx` 默认 `bg-primary` 近黑，`Settings` 切换按钮和领星页用 `bg-brand` 蓝，同一界面出现两套主操作色（`settings_1440.webp`、`relation_table_1440.webp`）。
3. **P0-3 非统一分类应用页严重左右失衡**：`fba_inventory_health_report` 页左栏只有 1 张小卡，右栏是长达 2700px 的文档滚动条，大面积空白（`non_unified_sample_1440_full.webp`）。
4. **P0-4 数据源分类彩虹徽标**：`AppPage.tsx:135-153` 用 sky/amber/indigo/emerald/violet/rose 六色哈希分配，把「状态色」和「分类色」混为一谈（`relation_table_1440.webp`、`sales_comparison_jijia_1440.webp`）。
5. **P0-5 同页 13 种圆角、10 种字号、7 种阴影**：无障碍/一致性肉眼可见的碎片化（DOM 实测：`dom_lingxing_download.json` 等 9 个 JSON）。

---

## 1. P0 — 明显丑 / 破坏一致性（优先改）

### P0-1 领星 ERP 导出页使用完全独立的设计语言

- **证据**：`lingxing_download_1440.webp`、`lingxing_download_1440_full.webp`、`hover_lx_primary_1440.webp`；`frontend/src/components/lingxing/lingxing-workbench.css:1-60, 99-105, 214-222, 321-325, 768-794`；`LingxingDownloadWorkbench.tsx:94-140, 232-234`。
- **为什么丑（对应 DESIGN.md）**：违反 §2.2「唯一主强调色」、§4.2「5 档圆角」、§4.3「单层阴影」、§6「克制动效」、§7.3/7.4。Hero 采用 `linear-gradient(125deg,#06172f,#0a2a57,#0d3c78)` + 两层 radial-gradient + 32px 网格伪元素 + 360px 同心圆，圆角 22px，标题 36px/680 字重，阴影 `0 20px 48px -26px rgba(6,28,62,0.65)`；分组变量含 `#8e5bd9`（紫）、`#0b8fa8`（青）、`#c77c00`（橙）；主按钮 `linear-gradient(135deg,#0071e3,#1b8cff)` + `box-shadow 0 8px 20px -8px rgba(0,113,227,0.65)`，hover 上浮 1px。旁边 `relation_table` 是白底 16px 圆角卡片，两张页面像两个产品。
- **建议改法**：
  - `.lx-hero` 改为 `.surface-card` 白底或浅 `brand-soft` 底，去掉 `::before`/`::after`、radial-gradient、深蓝渐变、重阴影；圆角 16px，内边距 `p-5 sm:p-6`；`.lx-hero-title` 改 `26px/600`。
  - `.lx-hero-metrics` 3 个统计块改为 `rounded-xl border border-hairline bg-white p-3`，数值 `text-base font-semibold tabular-nums`，不再 25px 大字。
  - `.lx-panel` 统一 `.surface-card`（16px + 单层阴影）；`.lx-group-card` 改 `rounded-xl border border-hairline`，选中态 `border-brand bg-brand-soft/40`，取消 `--lx-group-color`/`--lx-group-soft` 彩色描边与投影；分组图标改用中性 `.mono`/lucide 图标（每组可保留图标差异，颜色统一 `text-brand` 或 `text-ink-2`）。
  - `.lx-launch-action` 改 `background:var(--color-brand)`、无渐变无阴影、hover `opacity`/`background` 过渡 150ms、去掉 `translateY(-1px)`；`.lx-launch-secondary` 对齐标准次按钮。
  - 保留独立布局结构（左分组选择 + 右执行清单 + 底部运行方式），这是 owner 要求的「导出页独立设计、有惊喜感」的合理部分，但**惊喜感应来自清晰的任务流，而非换一套配色**。

### P0-2 主按钮颜色全站不统一（黑 vs 蓝）

- **证据**：`settings_1440.webp`（「切换」蓝底 vs 页头「刷新」白底，以及页头/按钮规范）；`relation_table_1440.webp`、`relation_table_preflight_1440.webp`（「开始处理」黑底，「16 个匹配文件」蓝底）；`hover_primary_1440.png` 实测 `bg=oklab(0.205 0 0 / 0.8)`；`frontend/src/components/ui/button.tsx:10-13`；`frontend/src/index.css:80-81`。
- **为什么丑（对应 DESIGN.md）**：§2.2「最多一个主强调色」、§5.2「主操作统一 bg-brand」。shadcn 默认 `--primary: oklch(0.205 0 0)` 近黑，与 MaxTech 的 `brand #0071e3` 冲突；`hover:bg-primary/80` 使黑色发灰。
- **建议改法**：`index.css:80-81` 将 `--primary: #0071e3; --primary-foreground: #fff;`；`ui/button.tsx:11` 改 `hover:bg-brand/90`；所有 `bg-primary` 处自然收敛为品牌蓝，同时移除领星页 gradient 按钮。

### P0-3 「数据处理」以外的应用页左右严重失衡、文档超长

- **证据**：`non_unified_sample_1440_full.webp`（1440×2701 全页：左侧「数据准备」卡仅占高约 480px，右侧「说明文档」从 y≈230 一直延伸到 y≈2680，左栏下方 2000px 纯空白）；`frontend/src/pages/AppPage.tsx:777-779, 1846-1895`。
- **为什么丑（对应 DESIGN.md）**：§1「适中密度、单栏纵向流为主」、§7.8「禁止左右失衡双栏」。8 个「亚马逊原报告-合并」分类应用走 `!isUnifiedLayout` 分支，用 `lg:grid-cols-[minmax(0,1.15fr)_minmax(280px,0.85fr)]` 双栏，把短操作卡与超长操作文档并排放，用户视线来回跳且左栏大片空白。
- **建议改法**：删除 `isUnifiedLayout` 分支差异，让**所有应用页统一单栏纵向流**（`space-y-5`）：页头 → 数据准备 → 运行进度 → 使用说明 → 说明文档（默认折叠或限高 `h-80 overflow-y-auto`，与现有 `DocsPanel collapsible` 一致）。若必须保留「产出表」区块，放在「使用说明」之前，与页头同宽。

### P0-4 数据源分类使用 6 色彩虹徽标，混淆语义色

- **证据**：`relation_table_1440.webp`（Listing 蓝 / 销量统计橙 / 领星产品表现紫 / 库存状况报告绿）、`sales_comparison_jijia_1440.webp`（关系表绿 / 积加销售表现橙）；`frontend/src/pages/AppPage.tsx:135-153` `SOURCE_BADGE_PALETTES`、`sourceBadgeClass`。
- **为什么丑（对应 DESIGN.md）**：§2.2「语义色只表达状态」、§5.3「分类徽标统一中性」。绿色被同时用于「库存状况报告」分类与「目录正常/已完成」状态，橙色同时用于「销量统计」分类与「周期数异常」警告，用户需要靠上下文分辨颜色含义；紫色/靛蓝违反「单一主强调色」。
- **建议改法**：删除 `SOURCE_BADGE_PALETTES` 与字符串哈希；分类徽标统一 `rounded-full border border-hairline bg-canvas px-2 py-0.5 text-2xs font-medium text-ink-2`；当前选中的数据源卡片用 `bg-brand-soft text-brand`。状态列仍用 `ok/warn/danger` 三色，语义不再冲突。

### P0-5 圆角、字号、阴影碎片化（跨页面一致性破坏）

- **证据**：`dom_lingxing_download.json`（13 种圆角、27 种背景色、7 种阴影、字号含 11/11.5/12/12.5/13.5/14.5/15.5/16/25/34/36px）、`dom_relation_table.json`（7 种圆角、字号含 11.04/12.42px 等由 `0.8rem`/`0.92em` 派生值）、`dom_settings.json`、`dom_runs.json`；`frontend/src/components/ui/button.tsx:26` `text-[0.8rem]`、`frontend/src/components/InlineText.tsx:27` `text-[0.92em]`、`frontend/src/pages/Runs.tsx:120` 与 `Settings.tsx:129` `text-[28px]`。
- **为什么丑（对应 DESIGN.md）**：§3.1「只用 5 档字号」、§4.2「5 档圆角」、§4.3「单层阴影」。浏览器实测的 12.42px/11.04px/12.8px 是相对字号计算出来的非整数像素，在 1440 屏上边缘发虚；同一页 5px/8px/9px/10px/14px/16px 圆角并列显得未校准。
- **建议改法**：按 `DESIGN.md` §3.1 / §4.2 / §4.3 批量替换；H1 全站 26px；button `sm` 用 `text-xs`（12px）或 `text-sm`（13.5px），内联 code 用固定 `text-xs`；删除 `shadow-[...]` 与 `lingxing-workbench.css` 中所有自定义阴影。

### P0-6 表格内重复彩色竖带与冗余状态徽标

- **证据**：`relation_table_1440.webp`、`relation_table_preflight_1440.webp`（前 4 行左侧各挂一个彩色来源徽标，后面 12 行同一「库存状况报告」分组留白，且每行右侧一个绿色圆形 ✓）；`sales_comparison_jijia_1440.webp`（「当前读取」「目录正常」两个绿色徽标并排，「检查状态」列 5 个「正常」徽标重复）；`AppPage.tsx:1292-1307, 1451-1465`、本地扫描表格 `分组` 列。
- **为什么丑（对应 DESIGN.md）**：§2.2「状态色克制」、§5.3「一个状态只出现一次」、§5.5「分组信息用同组首行表达」。文件表格中重复 16 个绿色 ✓ 没有提供新信息，反而把「状态检查」列变成绿色点阵，真正异常行会被淹没；两个绿色徽标并排是冗余。
- **建议改法**：
  - 本地扫描表格：分类只在每组首行显示（中性徽标），组间用稍强 `border-line` 分隔；「状态检查」列仅对非 `ok` 行显示 `warn`/`danger` 徽标 + 文案，正常行显示淡墨色 `✓`（`text-ok/70`）或仅在表头注明「全部正常」，避免 16 连绿。
  - `sales_comparison` 工作目录标题旁合并为一个状态徽标：`scan.exists ? '目录正常 · 当前读取' : '目录不存在'`，颜色由 `ok/warn` 决定，不再并列两个。

### P0-7 加载骨架屏无结构，与真实布局不匹配

- **证据**：`app_unavailable_1440.webp` 是 4 秒后 settled 的错误态；此前 800ms 骨架屏为「1 个 1128×112 白块 + 2 个 620×420 / 480×320 白块」（`AppPage.tsx:334-344`），与真实单栏四卡结构完全不同；截屏见 `app_unavailable_1440.webp` 前的瞬间（DOM 测量）。
- **为什么丑（对应 DESIGN.md）**：§5.7「骨架屏按真实结构绘制」。页面加载时先出现双栏大白块，数据到达后重排为单栏，产生明显布局跳动（CLS）。
- **建议改法**：`AppPageSkeleton` 改为单栏 `space-y-5`：页头卡 `h-[92px]` + 数据准备卡 `h-[320px]` + 使用说明卡 `h-[200px]` + 说明文档卡 `h-[180px]`，均用 `surface-card bg-white/60 animate-pulse`，内部加 2–3 条骨架线（表头/标题位置），宽度与真实结构一致。

---

## 2. P1 — 影响观感（第二批修）

### P1-1 顶栏与页头重复显示 tagline，且顶栏信息过密

- **证据**：`relation_table_1440.webp` 顶栏「关系表 · 把领星导出的源表合成一张统一关系表,并补全 MSKU 汇总」+ 页头卡片内又出现「关系表」与完全相同的 tagline；`three_in_one_1440.webp` 同样；`frontend/src/components/layout/Topbar.tsx:24-33, 79-91`、`AppPage.tsx:1171-1174`。
- **为什么丑（对应 DESIGN.md）**：§7.1「不再增加说明性副标题」、§5.9「顶栏只显示当前页名」。owner 已多轮明确不要副标题；顶栏右侧的状态胶囊「运行中 0 · 排队 0 | 并发上限 2」在空闲时占宽度且逗号/竖线混排；`sales_comparison` 虽已隐藏顶栏 tagline，但其他页未同步。
- **建议改法**：`Topbar.tsx` 移除 `Crumb.tagline` 渲染与 `resolveCrumbs` 中的 tagline 赋值；右侧胶囊在 running/queued 为 0 时只显示「并发上限 2」，有任务时显示「运行中 N · 排队 N · 上限 M」，用 `tabular-nums`。

### P1-2 侧栏 14 个蓝色渐变图标砖形成视觉噪音

- **证据**：全部 1440 截图左侧栏；`frontend/src/components/layout/Sidebar.tsx:146-153`、`index.css:180-183` `.app-icon-tile { background: linear-gradient(160deg,#4aa3ff,#0071e3); box-shadow: 0 4px 10px -4px rgba(0,113,227,0.55); }`。
- **为什么丑（对应 DESIGN.md）**：§2.2「单一主强调色面积受控」、§5.9「导航项图标砖用中性底」。14 个带蓝色发光的渐变方块让侧栏比主内容更抢眼，选中态的浅蓝底色反而不突出。
- **建议改法**：侧栏导航项的 `app-icon-tile` 改 `bg-canvas text-ink-2 border border-hairline`（无渐变无阴影）；选中项图标改 `bg-brand-soft text-brand`；仅左上角品牌 Logo 保留蓝色 `.app-icon-tile` 作为唯一品牌锚点。

### P1-3 页面标题层级混乱（26 / 28 / 36 / 17px 并存）

- **证据**：`dom_relation_table.json` H1 26px / 文档 H1 17px / 区块 H2 14.5px 与 13.5px 混用；`dom_settings.json` H1 28px；`dom_lingxing_download.json` H1 36px；`dom_runs.json` H1 28px。
- **为什么丑（对应 DESIGN.md）**：§3.1「页面 H1 唯一 26px，区块标题 14.5px」。跨页面切换时标题大小跳变，破坏「同一工具」的连续感。
- **建议改法**：`Runs.tsx:120`、`Settings.tsx:129` 的 `text-[28px]` 改 `text-[26px]`；`.lx-hero-title` 改 `26px`；`MarkdownView.tsx:135` 的 `h1` 保持 `text-lg`（17px）作为文档内标题，不作为页面 H1；「使用说明」「说明文档」折叠标题统一 `text-base font-semibold`（14.5px，与「数据准备」一致），不再 `text-sm`。

### P1-4 页头卡片过高、留白不对称

- **证据**：`relation_table_1440.webp` 页头卡高 91px（`p-5 sm:p-6`，标题 26px + tagline 13.5px），只有一行标题与两个按钮，卡片内部上下留白 24px；`three_in_one_1440.webp` 同；`dom_relation_table.json` cards[0] `h=91`。
- **为什么丑（对应 DESIGN.md）**：§1「适中密度」、§4.1「页头卡片与数据卡保持同一视觉重量」。去掉副标题后 91px 会显得更空。
- **建议改法**：移除 tagline 后页头卡改 `px-5 py-4`（高度约 72px）；按钮组与标题垂直居中（`items-center`），不再 `items-start`。

### P1-5 流程步骤图节点带阴影与权重胶囊，5 步挤成一条装饰带

- **证据**：`relation_table_1440.webp`、`relation_table_scrolled_1440.webp`、`sales_comparison_jijia_1440_full.webp`；`AppPage.tsx:253-276`。
- **为什么丑（对应 DESIGN.md）**：§5.6。每个节点含「圆形序号 + 名称 + 灰色权重胶囊 + 1px 阴影 + 箭头」，共 5 个白底小胶囊横向排列，视觉颗粒过细；权重是元信息，不应与步骤名同级。
- **建议改法**：按 DESIGN.md §5.6 去掉节点阴影与权重胶囊，权重改 `text-2xs text-ink-3 tabular-nums` 直接跟在步骤名后；整体放到「使用说明」卡片内而非独立突出位置。

### P1-6 表格行高偏低、数字未等宽对齐

- **证据**：`relation_table_1440.webp` 文件表格实测行高 38.66px（`computed_styles.json`），单元格 `py-2`；「大小」「修改时间」列未用 `.mono`；`font sizes` 出现 12.42px；`AppPage.tsx` 本地扫描表格。
- **为什么丑（对应 DESIGN.md）**：§3.2「数字列 `.mono tabular-nums`」、§4.1「行高约 44px」。文件大小 `47 MB` / `1.6 MB` 与日期在扫描结果中不对齐，列扫读困难。
- **建议改法**：单元格改 `px-3 py-2.5`（约 44px 行高）；大小/时间列加 `mono tabular-nums text-right`；表头 `text-xs font-medium text-ink-3`；数值列固定列宽避免跳动。

### P1-7 说明文档与「使用说明」两套卡片样式、文档内标题与页面标题冲突

- **证据**：`relation_table_scrolled_1440.webp`（「使用说明」卡片 + 「说明文档」卡片连续两张 16px 白卡，内容都是操作说明，边界靠「说明文档」里的 `应用 id: relation_table` 灰色条区分）；`AppPage.tsx:1123-1154, 440-523`、`MarkdownView.tsx:134-139, 196`。
- **为什么丑（对应 DESIGN.md）**：§5.1、§5.10。两张相邻卡片标题层级相同（13.5px），内容主题重叠；文档内 `h1` 17px 比外层卡片标题 13.5px 更大，层级倒置。
- **建议改法**：统一「使用说明」「说明文档」折叠卡片头部为 `text-base font-semibold`；若内容可合并则合并为一张「使用说明」卡片（内含处理阶段 + 操作文档，Markdown 标题降为 `text-base`）；不合并时至少统一头部样式与内边距 `p-4`，把 `应用 id` 条改为 `text-2xs text-ink-3` 内联标签，不占整行大灰条。

### P1-8 悬停态过弱、按钮缺少可感知反馈

- **证据**：`hover_secondary_1440.png`（实测 hover 后 `bg=oklch(0.97 0 0)`、`transform=none`、`boxShadow=none`，与静止态差异极小）；`hover_lx_primary_1440.webp`（渐变按钮上浮 + 发光过重，另一个极端）；`ui/button.tsx:7, 11-13`。
- **为什么丑（对应 DESIGN.md）**：§5.2、§6。普通按钮 hover 几乎不可见，领星按钮 hover 又过度，同一产品内交互反馈强度不一致。
- **建议改法**：主按钮 hover 仅 `bg-brand/90` + 150ms 过渡；次按钮 hover `bg-canvas border-line text-ink`，focus `ring-2 ring-brand/40`；active 1px `translate-y-px`；统一移除上浮与外发光。

### P1-9 设置页并发数选择器与「切换」按钮样式断裂

- **证据**：`settings_1440.webp`：并发数 1/2/3/4 为 `rounded-[14px]` 高 48px 的大方块，选中项蓝底；而「工作目录」卡里的「切换」按钮是高 32px 的蓝底小按钮，同一页两个蓝色主操作尺寸/圆角/字重完全不同；`Settings.tsx:245` 与 `Settings.tsx:303-350`。
- **为什么丑（对应 DESIGN.md）**：§5.2、§4.2。并发数选择器看起来像 4 个主 CTA，抢走「切换」的视觉权重。
- **建议改法**：并发数改分段控件 `inline-flex rounded-lg border border-hairline bg-canvas p-0.5`，选项 `h-8 rounded-md px-4 text-sm`，选中项 `bg-white shadow-none border border-brand-line text-brand font-medium`；「切换」改标准主按钮 `h-9 rounded-lg bg-brand px-4`；两个卡片标题与内边距对齐。

---

## 3. P2 — 锦上添花

### P2-1 运行记录页筛选栏与列表信息密度略失衡

- **证据**：`runs_1440.webp`：筛选胶囊「全部 6 / 排队中 0 / 运行中 0 / 已完成 5 / 失败 1 / 已取消 0」均分排列，0 项筛选与有数据筛选同权重；左侧列表项行高约 100px，右侧详情区顶部空白较多。
- **建议改法**：0 项筛选降为 `text-ink-3/60` 弱化；列表项压缩到约 76px（时间/耗时/产物数合并一行），状态徽标统一到右侧；详情区标题与状态徽标同行。

### P2-2 自由文本说明中的 Markdown 源码痕迹

- **证据**：`relation_table_1440.webp`、`three_in_one_1440.webp`「使用说明」卡片里直接显示 `**要求**：`、`**输出**：`、`**不支持 csv**`，`InlineText.tsx` 只处理 `**粗体**` 与反引号，未处理 `**` 连续出现在中文后紧跟冒号的情况（实际是后端文案里的字面 `**` 未被解析）；`MarkdownView.tsx:162` 段落 `leading-7`（28px）偏松。
- **建议改法**：先核对 `/api/docs/{id}` 文案是否多写了 `**` 转义；前端 `InlineText` 增强对 `**...**` 的解析容错，正文 `leading-6`（24px）。

### P2-3 1280×800 下领星页 Hero 指标卡换行拥挤

- **证据**：`lingxing_download_1280.webp` 与 `relation_table_1280.webp`：均无横向溢出（`scrollWidth === clientWidth`），但领星 Hero 在 1280 下标题与右侧 3 张指标卡间距变窄，步骤条贴近卡片下沿。
- **建议改法**：按 P0-1 改为浅色统一页头后自然消解；指标卡改 `flex flex-wrap gap-2`，在 `<768px` 单列堆叠。

### P2-4 空状态/错误态图标与文案可以更具体

- **证据**：`runs_1440.webp`「暂无运行记录」有图标与引导按钮（较好）；`app_unavailable_1440.webp` 显示原始 `未知应用: nonexistent`；`not_found_1440.webp` 为默认 NotFound。
- **建议改法**：应用不存在时把 `message` 放进 `<details>` 折叠的技术详情，主文案给「该应用不存在，请从左侧选择」；按 DESIGN.md §5.7 统一图标容器与按钮层级。

### P2-5 帮助图标热区偏小（16×16）

- **证据**：`HintBadge.tsx:20-27` `size-4`；`relation_table_1440.webp`「数据准备」标题旁与表格右上角的小 `?` 图标几乎难以点击。
- **建议改法**：热区 `size-6 rounded-full hover:bg-canvas`，图标 `size-3.5`，保持视觉尺寸不变但可点击面积扩大到 24×24（桌面端推荐 32×32）。

---

## 4. 设计取舍（推荐选项，不需要停下来问）

| 取舍点 | 推荐选项 | 理由 |
| --- | --- | --- |
| 领星导出页是否保留独立身份 | **保留独立结构（左分组 + 右执行清单 + 底部运行方式），但统一 token** | owner 明确要求「导出类页面做独立设计、有点惊喜感」；但惊喜感应来自任务流清晰度，而不是换一套深蓝渐变配色。统一后仍能一眼认出是独立工作台，同时不再像另一个产品。 |
| 说明文档默认展开还是折叠 | **默认折叠，或限高 `h-80 overflow-y-auto`** | 实测文档最长 2700px，默认全展开会把操作流程挤出首屏；统一页面单栏后折叠/限高可让「数据准备 → 开始处理」始终可见。 |
| 品牌蓝 `#0071e3` 在 canvas 上 12px 小字对比度 4.31:1 | **canvas 上的品牌小字改 `#0062c4`，按钮/选中底保持 `#0071e3` 白字（4.7:1）** | 既保留既有 token 体系，又让小字达标 WCAG AA，不改变主色身份。 |
| 是否引入深色模式 | **本阶段不引入** | `.dark` 变量是 shadcn 模板残留，业务页面全部按浅色语义 token 写死；补深色模式会成倍放大工作量且无实际需求。 |
| 圆角是否统一到 8px 而非 16px | **卡片 16px、内部容器 12px、控件 8px** | 16px 圆角已在 `.surface-card` 全站落地，owner 未反对；保留卡片层级、收紧其余部分，改动量最小且视觉稳定。 |

---

## 5. 截图索引

| 文件名 | 页面 / 状态 | 主要佐证 |
| --- | --- | --- |
| `relation_table_1440.webp` | 关系表 1440×900 | P0-2/4/5/6、P1-1/2/3/4/5、P2-2 |
| `relation_table_1440_full.webp` | 关系表全页 | P1-7（使用说明 + 说明文档）、P2-2 |
| `relation_table_1280.webp` | 关系表 1280×800 | 响应式无溢出基线 |
| `relation_table_preflight_1440.webp` | 关系表点击「仅预检」后 | P0-6（16 连绿 ✓）、P1-5 |
| `relation_table_scrolled_1440.webp` | 关系表滚动后 | P1-5、P1-7 |
| `three_in_one_1440.webp` / `_full.webp` / `_1280.webp` | 三合一汇总 | P1-1/3/7、P2-2 |
| `sales_comparison_jijia_1440.webp` / `_full.webp` / `_1280.webp` | 销量对比-积加 | P0-4/6、P1-5 |
| `lingxing_download_1440.webp` / `_full.webp` / `_1280.webp` | 领星 ERP 导出 | P0-1/5、P1-2/3、P2-3 |
| `hover_lx_primary_1440.webp` | 领星主按钮悬停 | P0-1、P1-8 |
| `runs_1440.webp` / `runs_1280.webp` | 运行记录 | P1-3、P2-1/4 |
| `settings_1440.webp` / `settings_1280.webp` | 设置 | P0-2、P1-3/9 |
| `non_unified_sample_1440_full.webp` | 库存状况报告（非统一分类） | P0-3 |
| `app_unavailable_1440.webp` | 应用不存在 | P0-7、P2-4 |
| `not_found_1440.webp` | 404 页 | P2-4 |

DOM 实测数据保存在 `docs/design-audit/before/dom_*.json`、`computed_styles.json`、`settings_styles.json`、`lx_styles.json`。
