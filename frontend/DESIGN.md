# Design System: MaxTech 数据工具台

> 本文件是 `work-maxtech` 前端设计的**单一事实来源**，下一阶段实现 worker 按此规范统一页面与组件。
> 规范来源：Google Stitch `taste-design`（语义设计系统）+ 本仓库 `frontend/src/index.css` 既有语义 token + owner 多轮设计反馈。
> 与 `taste-design` 原始模板的差异：本项目是**内部数据处理工具**，不是营销落地页；刻意不采用 Hero 内嵌图片排版、不对称大留白、持续微动效、3 列卡片等营销页手法，保留其「单一主强调色、严格排版、校准配色、克制动效、反 AI 套路」的核心约束。
>
> 标注约定：**[现状]** = 当前代码实测值；**[规范]** = 本文件要求的目标值。两者不一致处，以 **[规范]** 为准。

---

## 1. 视觉气质与密度定位

- **气质**：Google 式简洁、舒适、可信。像一台校准过的仪器：信息清楚、层级克制、没有装饰性噪音。owner 明确偏好「简洁舒适、用户体验优先、不要过度设计」。
- **密度**：**5 / 10（Daily App Balanced，适中密度）**。一屏内可容纳一张页头 + 一张主数据卡 + 说明区开头；表格行高约 44px，不压缩到密集表格，也不铺张成画廊。
- **布局方差**：**2 / 10（Predictable Symmetric）**。内部工具的多个应用页必须可预测、可扫读；除「领星 ERP 导出」保留独立工作流结构外，不追求不对称创意排版。
- **动效强度**：**2 / 10（Static Restrained）**。只做 150ms 级别的颜色/边框/透明度过渡与 1px 按压反馈，不做持续循环动画（运行中的状态指示器除外）。
- **结构原则**：单栏纵向流为主，视觉重心稳定；内容区最大宽度 1128px（由侧栏 248px + main 左右 32px 内边距自然得出），不额外嵌套多重卡片。

---

## 2. 配色与角色（Calibrated Color）

**唯一主强调色：`brand` #0071e3**（饱和度约 100% 但仅用于交互强调，面积严格受控；不引入第二主色）。

### 2.1 基础语义色（沿用 `frontend/src/index.css:43-57`）

| Token                 | Hex       | 角色（用途）                                                          | 禁用场景                             |
| --------------------- | --------- | --------------------------------------------------------------------- | ------------------------------------ |
| `--color-canvas`      | `#f5f5f7` | 页面底色、表头底色、弱分区背景、禁用/只读底                           | 不做卡片主表面（卡片用纯白）         |
| `--color-ink`         | `#1d1d1f` | 页面标题、主正文、关键数值                                            | 禁用纯黑 `#000000`                   |
| `--color-ink-2`       | `#48484d` | 次级标题、表头文字、常规正文、次要按钮文字                            | 不用于 12px 以下长文本（改用 ink-3） |
| `--color-ink-3`       | `#6e6e73` | 辅助说明、时间/单位、占位文字、元数据                                 | 不用于核心操作标签或必读提示         |
| `--color-hairline`    | `#e8e8ed` | 卡片边框、表头/行分隔线、区块分隔线（1px）                            | 不叠加多层边框制造「框中框」         |
| `--color-line`        | `#d6d6dc` | 流程箭头、分隔竖线、需要比 hairline 更清晰的结构线                    | 不做卡片外框                         |
| `--color-brand`       | `#0071e3` | **唯一主强调色**：主按钮底色、侧栏/导航选中态、链接、聚焦环、帮助图标 | 不用于大面积背景、装饰渐变、多色徽标 |
| `--color-brand-soft`  | `#eaf2fd` | 选中态底色、主强调徽标底、关键数字角标底                              | 不用于整页 Hero 大背景               |
| `--color-brand-line`  | `#c9e0fb` | 选中态细边框、引用块左边框                                            | 不做强阴影替代                       |
| `--color-ok`          | `#1d7d4d` | 成功状态：预检通过、目录正常、文件就绪、已完成                        | 不用于普通分类标签                   |
| `--color-ok-soft`     | `#e8f7ef` | 成功提示条底、状态标签底                                              | 同上                                 |
| `--color-warn`        | `#9a6700` | 警告状态：周期数异常、目录不存在、Mock 数据提示                       | 不用于普通分类标签                   |
| `--color-warn-soft`   | `#fff4e0` | 警告提示条底、状态标签底                                              | 同上                                 |
| `--color-danger`      | `#d70015` | 错误状态：预检失败、任务失败、清空/删除按钮                           | 不用于普通分类标签                   |
| `--color-danger-soft` | `#ffecec` | 错误提示条底、状态标签底                                              | 同上                                 |

### 2.2 色彩纪律

- **语义色三件套（ok / warn / danger）只表达状态**，不用于「数据源分类」「分组标识」等中性信息。
- **[规范]** 数据源分类徽标统一使用中性样式：`bg-canvas text-ink-2 border border-hairline`；选中/当前来源才允许 `bg-brand-soft text-brand`。**[现状]** `AppPage.tsx:135-153` 定义了 6 色 rainbow palette（sky / amber / indigo / emerald / violet / rose），必须移除。
- **[规范]** 页面主按钮统一 `bg-brand text-white hover:bg-brand/90`。**[现状]** `ui/button.tsx:11` 的 `default` 用 `bg-primary`（oklch(0.205 0 0) 近黑），导致同一页出现黑色主按钮 + 蓝色强调，必须收敛；建议把 `:root --primary` 改为 `#0071e3`、`--primary-foreground` 为 `#ffffff`，同时修正 `hover:bg-primary/80` 的发灰问题。
- **对比度下限**：正文与背景 ≥ 4.5:1。实测 `#0071e3` 在 `#f5f5f7` 上为 4.31:1（12px 小字不达标），故 canvas 上的品牌小字改用 `#0062c4`（≥ 5.4:1）；`#6e6e73` 在 canvas 上 4.66:1（勉强达标，不缩小字号）。
- **禁用**：霓虹渐变、紫色/青色发光、营销页深蓝 Hero 多色渐变、纯黑背景、彩色投影。

---

## 3. 字体与字号层级（Typography）

- **字体**：`Geist Variable`（`index.css:4, 10`）。仪表/软件界面只用 Sans-Serif；禁止 Inter、衬线字体、定制鼠标光标。
- **等宽字体**：`.mono`（`ui-monospace, 'SF Mono', 'Cascadia Mono', ...`，`index.css:184-187`），用于文件路径、文件名、ID、代码、耗时/大小/时间等数字列。

### 3.1 字号阶梯（只用这 5 档 + 页面 H1）

| 层级        | Token / 值            | 字重 / 行高                                  | 用途                                                                 |
| ----------- | --------------------- | -------------------------------------------- | -------------------------------------------------------------------- |
| 页面 H1     | `text-[26px]`（26px） | 600 / `leading-tight` / `tracking-[-0.02em]` | 每个应用页、运行记录、设置页**唯一**页面主标题（全站统一）           |
| 文档标题    | `text-lg`（17px）     | 600 / 1.4                                    | 仅用于「说明文档」Markdown 的 `#` 标题；不再作为页面 H1              |
| 区块标题    | `text-base`（14.5px） | 600 / 1.45                                   | 卡片标题：「数据准备」「使用说明」「说明文档」「工作目录」「并发数」 |
| 正文 / 控件 | `text-sm`（13.5px）   | 400 / 1.55（控件居中）                       | 按钮、输入框、表格主内容、列表正文、文档正文                         |
| 次级信息    | `text-xs`（12.5px）   | 400 / 1.5                                    | 表头、说明文字、辅助标签、提示条正文                                 |
| 元信息      | `text-2xs`（12px）    | 400~500 / 1.4                                | 徽标、阶段节点、时间戳、文件大小、ID、分组名                         |

**[规范]** 禁止出现 11px / 11.04px / 11.5px / 12.42px / 12.8px / 15.5px / 28px / 36px 等阶梯外字号。
**[现状]** `ui/button.tsx:26` 的 `text-[0.8rem]`（12.8px）、`Settings.tsx:129` 与 `Runs.tsx:120` 的 `text-[28px]`、`lingxing-workbench.css:101` 的 `clamp(26px,3.4vw,36px)` 均需收敛到上表。

### 3.2 数字与对齐

- 所有数字（文件大小、行数、百分比权重、耗时、并发数、运行中/排队数、日期时间）统一 `tabular-nums`；表格数值列加 `.mono` 并右对齐，日期时间列 `.mono tabular-nums`。
- **[现状]** `relation_table` 文件表格的「大小」「修改时间」列未用 `.mono`（`AppPage.tsx` 本地扫描表格）。
- 正文行宽不超过 65ch；中文说明段落用 `leading-6`（24px），不再用 `leading-7`（28px，`MarkdownView.tsx:162,172,196`）。

---

## 4. 间距、圆角、边框、阴影

### 4.1 间距节奏（8px 基准）

| 位置         | 规范值                              | 说明                                            |
| ------------ | ----------------------------------- | ----------------------------------------------- |
| 页面主区间距 | `space-y-5`（20px）                 | 卡片与卡片之间统一 20px                         |
| main 内边距  | `px-4 py-5 sm:px-6 lg:px-8 lg:py-7` | 保持 `AppLayout.tsx:43`，1440 视口下左右各 32px |
| 卡片头部     | `px-4 py-3`（16px / 12px）          | 1px `border-b border-hairline`                  |
| 卡片内容区   | `p-4`（16px）或 `p-5`（20px）       | 同一张卡片内只允许一种水平内边距                |
| 页头卡片     | `p-5 sm:p-6`（20 / 24px）           | 与其他卡片保持同一视觉重量，不额外加高          |
| 表格单元格   | `px-3 py-2.5`（12px / 10px）        | 行高约 44px（含 13.5px 文字），表头 `py-2`      |
| 表单项间距   | `space-y-4`（16px）                 | 标签与输入框间距 6px（`gap-1.5`）               |
| 按钮组间距   | `gap-2`（8px）                      | 不混用 `gap-1.5` / `gap-3`                      |
| 侧栏导航项   | `h-9 rounded-[10px] px-2.5`         | 分组间距 `mb-2`、项间距 `space-y-1`             |

### 4.2 圆角（收敛到 5 档）

| 元素                             | 规范值    | 对应 Tailwind    |
| -------------------------------- | --------- | ---------------- |
| 页面卡片 `.surface-card`         | **16px**  | `rounded-2xl`    |
| 卡片内嵌容器 / 提示条 / 输入框组 | **12px**  | `rounded-xl`     |
| 按钮 / 输入框 / 表格内框         | **8px**   | `rounded-lg`     |
| 侧栏图标砖 / 导航项              | **10px**  | `rounded-[10px]` |
| 徽标 / 状态胶囊 / 圆点           | **999px** | `rounded-full`   |

**[现状]** 单页实测出现 13 种圆角（5/6/7/8/9/10/11/14/16/22/999px，`dom_lingxing_download.json`），必须清理。禁止 `22px` 大圆角、`5px` 碎圆角。

### 4.3 边框与阴影

- 边框统一 1px `border-hairline`（需要更强区分时用 `border-line`）；**禁止** `border-brand` 与 4px 光环叠加、禁止虚线边框作为常规容器（仅文件上传拖拽区允许 `border-dashed`）。
- 阴影全站只允许 `.surface-card` 这一层：
  ```css
  box-shadow:
    0 1px 2px rgba(0, 0, 0, 0.04),
    0 8px 24px -16px rgba(0, 0, 0, 0.14);
  ```
  **[现状]** `lingxing-workbench.css:31, 219-222, 323-325, 781` 存在 7 种阴影，包括蓝色外发光，必须移除。
- 选中态优先用 `bg-brand-soft + border-brand-line`（必要时 1px `border-brand`），**不用**彩色投影。

---

## 5. 组件规范

### 5.1 卡片（`.surface-card`）

- 白底 `#ffffff` + 1px `border-hairline` + 16px 圆角 + 上述单层阴影。
- 结构：`头部（px-4 py-3，border-b hairline）` → `内容（p-4 或 p-5）`。卡片头部放区块标题 + 右侧操作；不再套第二层白底卡片。
- 折叠卡片（「使用说明」「说明文档」）：头部整行可点，左侧 `ChevronRight` 旋转 90° 展开，展开时头部带 `border-b border-hairline`。
- 禁止 3 列等宽卡片行、禁止卡片内再嵌大卡片做分组。

### 5.2 按钮

| 变体     | 样式                                                                                                                    | 用途                                                      |
| -------- | ----------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| 主操作   | `h-9 rounded-lg bg-brand px-4 text-sm font-medium text-white`；hover `bg-brand/90`；active `translate-y-px`             | 每屏最多 1 个：「开始处理」「创建导出任务」「前往关系表」 |
| 次操作   | `h-9 rounded-lg border border-line bg-white px-4 text-sm font-medium text-ink`；hover `bg-canvas`                       | 「仅预检」「重新扫描」「打开输入目录」「刷新」            |
| 危险操作 | `h-9 rounded-lg border border-danger/25 bg-danger-soft px-4 text-sm font-medium text-danger`；hover `bg-danger-soft/70` | 「清空」                                                  |
| 紧凑     | `h-7 rounded-lg px-2.5 text-xs`（仅表格行内/卡片头部小工具）                                                            | 「重试」「选择」                                          |
| 禁用     | `opacity-50 cursor-not-allowed`，保持底色不变                                                                           | 不额外改文字色或加条纹                                    |

- 图标统一 `size-4`（紧凑 `size-3.5`），与文字 `gap-1.5`。
- 聚焦态：`focus-visible:ring-2 focus-visible:ring-brand/40 focus-visible:outline-none`。
- 禁止渐变按钮、蓝色外发光、hover 上浮位移、自定义光标。

### 5.3 徽标 / 状态标签

- 统一 `inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-2xs font-medium leading-4`，语义色底 + 同色系深字，可选 1px `border`：
  - `ok`：`bg-ok-soft text-ok`
  - `warn`：`bg-warn-soft text-warn`
  - `danger`：`bg-danger-soft text-danger`
  - 中性/来源：`bg-canvas text-ink-2`
  - 当前强调：`bg-brand-soft text-brand`
- 运行中状态点仅 `queued`/`running` 允许 `animate-pulse`；其余状态禁止循环动画。
- **[规范]** 一个状态只出现一次：不要在「本地工作目录」标题旁同时并列「当前读取」和「目录正常」两个绿色徽标（`AppPage.tsx:1292-1307`）。

### 5.4 输入框

- `h-9 rounded-lg border border-line bg-white px-3 text-sm text-ink`；placeholder `text-ink-3`。
- 标签在上方 `mb-1.5 text-xs font-medium text-ink-2`；错误文案在下方 `mt-1 text-xs text-danger`；聚焦 `border-brand ring-2 ring-brand/25`。
- 只读路径/ID 用 `.mono text-xs` + `bg-canvas`；禁用态 `bg-canvas opacity-60`。
- 禁止浮动标签、彩色底输入框。

### 5.5 表格

- `w-full border-collapse text-left text-sm`；表头 `bg-canvas text-xs font-medium text-ink-3`，单元格 `border-b border-hairline px-3 py-2.5`，行高约 44px；行内 hover `bg-canvas/50`。
- 数值列右对齐 + `.mono tabular-nums`；文件名列允许 `truncate` + `title` 完整路径；状态列居中。
- 分组信息用「同组首行显示分类徽标 + 组间稍强分隔线」表达，不把分类徽标重复在每一行造成彩色竖带。
- 长表格滚动容器 `max-h-64 overflow-auto`，表头 `sticky top-0 bg-canvas`。

### 5.6 流程步骤图（`StageFlow`）

- 横排 `flex flex-wrap items-center gap-1.5`，每个节点：`rounded-lg border border-hairline bg-white px-2.5 py-1.5 text-2xs font-medium text-ink-2`，无阴影。
- 序号：`size-5 rounded-full bg-brand-soft text-brand text-2xs font-semibold tabular-nums`。
- 权重：直接跟在名称后 `text-2xs text-ink-3 tabular-nums`（如 `55%`），不再单独套胶囊；节点间 `ChevronRight size-4 text-line`。
- **[现状]** `AppPage.tsx:253-276` 的节点带额外阴影和权重胶囊，5 步挤在一行显琐碎，按上条简化。

### 5.7 空状态 / 加载态 / 错误态

- **空状态**：`surface-card` 居中 `py-14`，可选 `size-12 rounded-2xl bg-brand-soft text-brand` 图标 + `text-base font-semibold` 标题 + `text-sm text-ink-3 max-w-md` 说明 + 一个明确的下一步操作（如「去设置页配置工作目录」）。禁止只写「暂无数据」。
- **加载态**：骨架屏按真实结构绘制（页头 1 行 + 表格 5 行 + 说明 2 段），底色 `bg-canvas`，圆角与真实卡片一致；旋转图标仅用于按钮内或短时请求。禁止三个无结构的大白块（`AppPage.tsx:334-344`）。
- **错误态**：`rounded-xl border border-danger/25 bg-danger-soft p-3 text-sm text-danger`，左侧 `CircleAlert size-4`，包含「发生了什么 + 下一步动作（重试/检查设置）」；不要把后端原始异常直接堆给用户。

### 5.8 提示条（Notice）

统一 `rounded-xl border px-3 py-2.5 text-sm leading-6 flex items-start gap-2` + `size-4 shrink-0` 图标：

| 类型    | 样式                                          | 图标          |
| ------- | --------------------------------------------- | ------------- |
| success | `border-ok/25 bg-ok-soft text-ok`             | `CircleCheck` |
| warn    | `border-warn/25 bg-warn-soft text-warn`       | `CircleAlert` |
| error   | `border-danger/25 bg-danger-soft text-danger` | `CircleAlert` |
| info    | `border-brand-line bg-brand-soft text-brand`  | `Info`        |

辅助说明图标 `HintBadge`：热区至少 `size-6`（24×24），图标 `size-3.5 text-ink-3`，hover `text-brand`。

### 5.9 侧栏与顶栏

- 侧栏 `248px`（折叠 `76px`），毛玻璃 `rgba(255,255,255,0.68)` + `blur(20px)` + 1px `border-hairline`（保留现状）。
- 导航项图标砖统一 `bg-canvas text-ink-2`（**非蓝色渐变**）；仅左上角品牌 Logo 保留 `app-icon-tile` 蓝色作为唯一品牌锚点；选中项 `bg-brand-soft font-semibold text-brand`。
- 顶栏 `h-14` 只显示当前页名（**不拼接 tagline**），右侧状态胶囊仅在实际有运行中/排队任务时显示计数，空闲态只保留简洁并发上限信息。

### 5.10 文档区

- 「使用说明」「说明文档」使用同一折叠卡片外观与内边距；Markdown 正文 `text-sm leading-6 text-ink-2`，标题 `text-base font-semibold text-ink`，代码块 `mono text-xs bg-canvas rounded-xl`。

---

## 6. 动效规范（Restrained Motion）

- 唯一缓动：`cubic-bezier(0.2, 0, 0, 1)`（等价 Tailwind `ease-out`）；时长 **150ms**。
- 允许的过渡：`background-color`、`border-color`、`color`、`opacity`、`transform`（仅 `active:translate-y-px` 1px 按压、`ChevronRight rotate-90`）。
- 允许的持续动画：仅 `queued`/`running` 任务状态点 `animate-pulse`、按钮内加载 `LoaderCircle animate-spin`。
- **禁止**：`animate-bounce` / `float` / `shimmer` 常驻循环、hover 上浮、无限渐变流动、 staggering 入场、视差、动画 `top/left/width/height`、重型 blur 滤镜叠加。

---

## 7. 反模式清单（NEVER DO）

1. **不再增加说明性副标题**：侧栏应用项不显示 tagline，顶栏不拼接 tagline，应用页头不重复同一句 tagline（owner 已连续多轮明确「不要」）。
2. **最多一个主强调色**：禁止 6 色数据源徽标彩虹、禁止营销页多色渐变 Hero、禁止紫色/青色/橙色装饰色。
3. **禁止纯黑 `#000000`、霓虹发光、彩色投影、渐变按钮**。
4. **禁止圆角与阴影自由发挥**：只见第 4.2 / 4.3 节列出的 5 档圆角与 1 层阴影。
5. **禁止阶梯外字号**：11 / 11.5 / 12.42 / 12.8 / 15.5 / 28 / 36px 一律收敛到 §3.1。
6. **禁止框中框**：卡片内不再套白底大卡片；用 `border-hairline` 分隔或留白表达层级。
7. **禁止同页双主按钮**：黑底 + 蓝底、渐变蓝 + 黑色并存属于一致性破坏。
8. **禁止左右失衡双栏**：文档区动辄 2700px 而左栏空白的布局不可接受；应用页统一单栏纵向流。
9. **禁止无结构骨架屏与裸异常文案**：加载态要匹配真实布局，错误态要给下一步。
10. **禁止虚构数据、AI 套话与装饰性「LABEL // YEAR」式排版**：本工具只展示真实扫描/预检/运行结果。
11. **禁止 Inter、衬线字体、emoji 与定制鼠标光标**。
12. **禁止过度设计**：不为「惊喜感」牺牲可读性；领星导出页的独立身份须在统一 token 内实现（见审计报告 §取舍）。

---

## 8. 落地验收清单（下一阶段 worker 自检）

- [ ] `frontend/src/index.css`：`--primary` 指向 `#0071e3`，保留所有语义 token，圆角 token 与第 4.2 节一致；无新增颜色变量。
- [ ] 所有应用页 H1 为 26px；无 28px / 36px 页面标题。
- [ ] `sourceBadgeClass` 的 6 色 palette 移除，来源徽标统一中性/单一强调。
- [ ] `lingxing-workbench.css`：去掉深蓝渐变 Hero、网格/同心圆伪元素、多色分组变量、蓝色外发光与渐变按钮；圆角收敛到 16/12/8。
- [ ] 全局无 11 / 11.5 / 12.42 / 12.8 / 15.5px 字号，数字列带 `tabular-nums`。
- [ ] 1440×900 与 1280×800 截图对照 `docs/design-audit/before/` 与 `docs/design-audit/after/`，无横向溢出、无左右失衡长文档。
- [ ] `pnpm build` 与 `pnpm lint` 通过（按 `frontend/AGENTS.md`）。
