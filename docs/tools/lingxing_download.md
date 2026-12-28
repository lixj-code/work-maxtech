# 领星 ERP 导出（lingxing_download）

用 Python + Playwright 驱动**本机 Chrome**，在领星 ERP 里自动完成：

```
登录（首次手动） → 逐页设置筛选 → 点导出建任务 → 导出中心等全部生成成功 → 统一下载
```

只负责"把文件导下来"，不做清洗；导出的 `Listing*.xlsx` / `产品表现MSKU*.xlsx` 直接喂给 `relation_table`。

## 装依赖

依赖装进仓库现有 venv（不新建环境、不下载 Chromium 内核，直接用本机 Chrome）：

```bash
source .venv/Scripts/activate
uv pip install playwright
```

## 首次运行（登录）

不直接复用日常 Chrome 的默认 profile（运行时会锁，Chrome 136+ 也禁止自动化占用默认 profile），
改用专用 profile `lingxing_download/.chrome-profile`，登录态存在这里，之后免登录。

两种起步方式：

```bash
# 方式一(推荐): 先从本机 Chrome 复制 profile, 争取免登录(必须先完全退出 Chrome)
python -m lingxing_download --bootstrap-profile

# 方式二: 直接跑, 弹出登录页后手动点一下登录(密码管理器会记住)
python -m lingxing_download --tasks listing_us
```

## 命令

```bash
# 全部 8 个任务(listing 4 个 + 产品表现 4 个)
python -m lingxing_download

# 只跑某几个
python -m lingxing_download --tasks listing_all,product_performance_asin_day

# 指定日期范围(默认已经是 t-2 往前推 30 天)
python -m lingxing_download --start 2026-11-02 --end 2026-12-01

# 产品表现只导美国/德国(默认 ALL 全选)
python -m lingxing_download --tasks product_performance_msku_day --perf-countries US,DE

# 逐站点验收: 每个站点单独一个 Listing 任务, 筛选结果 0 条的站点自动跳过不导出
python -m lingxing_download --sites "US,FR,UK,DE,CA,JP,AU,ES,IT,SA,MX,AE,NL,SE,BE,PL,IE,SG,TR,BR"

# 首次调试: 每次点导出前暂停, 人工核对页面设置
python -m lingxing_download --manual

# 定位自检: 打印每条 XPath 命中数量 + 命中元素 HTML + 所有可见 input, 不点任何东西
python -m lingxing_download --check

# 页面元素探测(找不到元素时用)
python -m lingxing_download --probe listing
python -m lingxing_download --probe performance
python -m lingxing_download --probe download_center

# 导出中心结构诊断: 打印表头文案、原始/有效行数、每行解析出的编号/名称/时间/状态
python -m lingxing_download --center-dump

# 兜底: 不建任务, 直接按编号下载(列表已生成好但程序认不出来时用)
python -m lingxing_download --download-ids "listing_us=2128423619844808706,listing_jp=2128423619844808707"

# 只建任务: 打完导出就退出, 打印可复制的「任务名=编号」清单(不等生成、不下载)
python -m lingxing_download --tasks product_performance_asin_day --submit-only

# 补下载: 读上次的清单, 只下还没拿到的(文件名按清单里的任务配置 + 日期范围重建)
python -m lingxing_download --from-manifest lingxing_download/logs/tasks_20261204_101010.json
```

`--submit-only` 适合「导出后要等十几分钟」的日粒度任务：先建任务走人，过一阵再补下载。
两步都写同一份 `logs/tasks_*.json`，`--from-manifest` 只处理状态不是「已下载」且带编号的条目，
已下载的不会重复下；下载完把结果合并回清单并另存一份新文件。

`--download-ids` 只给编号也能跑（`--download-ids 2128423619844808706`），此时文件名用编号代替任务名。

## 定位方式（XPath）

关键控件全部用实测 XPath（`pages/base.py` 顶部 `XPATH` 表 + `EXPORT_ICON_XPATH`）：

| 控件 | XPath |
| --- | --- |
| 导出按钮 | `//i[contains(concat(' ',normalize-space(@class),' '),' lx_table_download ')]` |
| 子体 | `//label[contains(@class,'el-radio-button')][normalize-space(.)='子体']` |
| 重置 | `//button[normalize-space(.)='重置']` |
| 国家输入 | `//input[@placeholder='国家' or @placeholder='全部国家']` |
| 日期开始/结束 | `//input[@placeholder='开始日期']` / `'结束日期'` |
| 维度 tab | `//div[contains(@class,'el-tabs__item')][normalize-space(.)='ASIN']` |

> 注意：同页还有 `lx_tab_download`（收藏）等相似图标，导出必须精确匹配 `lx_table_download`。
> 改完定位先跑 `--check` 验证命中数量，再跑真实流程。

## 任务表

| 任务名 | 页面 | 国家 | 维度 | 币种 | 日期 |
| --- | --- | --- | --- | --- | --- |
| `listing_us` | `/erp/listing` | 美国 | — | — | 无 |
| `listing_op_tb` | `/erp/listing` | 美国、MX、JP、SA、AE | — | — | 无 |
| `listing_all` | `/erp/listing` | 全选 | — | — | 无 |
| `listing_jp` | `/erp/listing` | 日本（单站点测试用） | — | — | 无 |
| `product_performance_asin_day` | `/erp/productExpressionNew` | 全选（可 `--perf-countries` 覆盖） | ASIN | 原币种 | 日 |
| `product_performance_msku_day` | 同上 | 同上 | MSKU | CNY | 日 |
| `product_performance_msku_month` | 同上 | 同上 | MSKU | CNY | 月 |
| `product_performance_msku_all` | 同上 | 同上 | MSKU | CNY | 总 |

任务定义在 `lingxing_download/config.py` 的 `TASKS`，国家用代码（US/MX/JP/SA/AE/DE…），
中文文案在 `COUNTRY_ALIASES` 里映射，页面显示新写法时往里加。

## 站点（--sites）

`--sites` 按给定顺序给**每个站点生成一个任务**（`listing_us`、`listing_fr`…），
和 `--tasks` 不同：它不需要在 `TASKS` 里预先定义，同一个站点一个导出任务，失败能精确定位。

| 写法 | 实际代码 | 说明 |
| --- | --- | --- |
| `UK` | `GB` | 用户习惯写 UK，领星面板是「英国」 |
| `AU` | `AU` | 页面文案是**「澳洲」**，不是「澳大利亚」 |
| `BE` / `IE` | 同 | 比利时 / 爱尔兰（2026-12-03 新增） |

实测（2026-12-03）级联面板里的叶子站点：

```
北美洲: 美国 加拿大 墨西哥 巴西
欧洲:   英国 意大利 德国 法国 西班牙 荷兰 瑞典 土耳其 波兰 比利时 爱尔兰 埃及
直接:   印度 日本 澳洲 阿联酋 新加坡 沙特阿拉伯
```

**注意 `Task.countries` 必须是元组**：单个站点写 `("US",)`，写成 `("US")` 会退化成字符串
`"US"`，被逐字符遍历成 `U`/`S`。`config.py` 的 `__post_init__` 会直接拦下这种写法。

## 按筛选结果条数决定导不导出

选完国家后领星会**自动查询**（不用点「查询」），但数据量大时要几秒才刷新，所以不能固定 sleep：

1. `click_reset` 后**不等**总数稳定，只随手读一个基准值 `table_total`（重置只是清掉上个站点残留，
   紧接着选国家会再触发一次查询，等它落定纯属浪费）
2. 选完国家后 `wait_total_settled(previous=基准值, require_change_s=15, timeout_s=90)`：
   前 15 秒要求总数变化（证明筛选真的生效），过了宽限期只要求连续两轮稳定 ——
   否则「筛选后总数恰好没变」（如单站点数量等于全量）会白等到 90 秒超时
3. `共 0 条` → 直接跳过，不建导出任务，结果里记为 `[SKIP]`
4. `> 0 条` → 继续点导出

实测：全站 62687 条；重置后约 3 秒刷新完；单站点（如土耳其 73 条）约 3.4 秒生效。

## 日期口径

结束日 = 今天 - 2，起始日 = 结束日 - 29（含头尾共 30 天）。

今天 2026-12-03 → `2026-11-02 ~ 2026-12-01`。可用 `--start/--end` 覆盖。

## 每页做的事

**Listing**：等列表 → 子体单选（默认已选）→ 重置 → 等总数稳定 → 国家级联多选 →
等总数刷新 → **0 条则跳过导出** → 点工具栏 `lx_table_download` 图标 → 弹窗处理。

**产品表现**：打开页面 → 点页面「重置」清空残留筛选 → 点工具栏 `lx_table_download` 图标 →
**在导出弹窗里一次配完**（维度 / 国家 / 币种 / 粒度 / 日期）→ 字段全选 → 点「导出」→
等「导出文件准备中」通知。详见下节。

## 产品表现：先点导出，再在弹窗里配筛选

产品表现的导出弹窗自带一整行配置，不用在外层页面上点。实测（2026-12-04）配置行 DOM 顺序固定：

| # | 控件 | 说明 |
| --- | --- | --- |
| 1 | `.el-select:not(.is-multiple)` 第 1 个 | 维度，`div[value]=asin`，选项 ASIN / ASIN全球汇总 / 父ASIN / MSKU / SKU / SPU |
| 2 | `.el-cascader` `input[placeholder=全部国家]` | 国家，和 Listing 同一套级联（hover 展开） |
| 3 | `.el-select.is-multiple` 第 1 个 | 店铺，默认全部店铺，不动 |
| 4 | `.el-select:not(.is-multiple)` 第 2 个 | 币种，原币种 / CNY / USD / EUR / JPY / SAR … |
| 5 | `.el-select.is-multiple` 第 2 个 | 广告范围，默认全部广告，不动 |
| 6 | `.el-date-editor.export-date` | 日期，两个 `el-range-input`（开始/结束） |
| 7 | `.el-radio-group.export-view-type` | 粒度，radio value = `summary`(总) / `day`(日) / `week`(周) / `month`(月) |

> 弹窗里还有第 3 个非多选 `el-select`，是「模板名称」，不要动。

三个必须注意的点：

1. **字段默认一个都不选**（实测 0/171）。产品表现的按钮文案是「**全选所有**」，
   不是 Listing 的「全选」。只认「全选」会匹配不到、静默跳过，导出空字段的表。
   点完变「取消全选」，选中 163~169 个字段。代码里还会校验 `选中数 == 0` 直接报错。
2. **点「导出」后必须等「导出文件准备中」通知**（`h2.el-notification__title`），
   实测约 **2.5 秒**出现。此时配置弹窗**还开着**，所以不能用「弹窗消失」判断提交成功；
   通知几秒后自己消失，必须边点边轮询。等不到通知 = 任务没进导出中心，直接报错。
3. **弹窗配置会带着页面当前筛选**（默认可能是上次留下的巴西），所以先点页面「重置」再打开弹窗，
   否则国家会累加成 2 个（校验会报「选多了」）。

## 落盘文件名

统一以**报告类型**开头，规则只有一处：`Task.file_stem()`。

| 页面 | 格式 | 例 |
| --- | --- | --- |
| 产品表现 | `产品表现 <维度> <粒度> <起>-<止> <国家>.xlsx` | `产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU.xlsx` |
| Listing | `Listing <国家>.xlsx`（Listing 不按日期筛选，不带日期段） | `Listing US+MX+JP+SA+AE.xlsx` |

- 国家段用 `+` 拼代码；`ALL`（全选）显示为 `全站`
- 日期段只在 `use_date_range=True` 的任务上出现
- 任务名用英文（`product_performance_asin_day`），文件名用中文/报告类型
- 补下载（`--from-manifest`）靠清单里的任务配置 + 日期范围重建同一个名字，不会退化成
  `ProductExpression20261203_xxx.xlsx`；只有旧清单缺任务配置时才退回报告名称
- 同名文件自动加 `(1)(2)`，不覆盖

**导出弹窗（两页共用）**：
1. 勾「数据筛选 - 按页面数据导出」
2. 「导出字段」按钮：显示 `取消全选` = 当前已全选，**不点**；显示 `全选` 才点
3. 点右下角 `导出`（不是「确定」）

> 需要看真实 DOM 时用 `LX_SAVE_HTML=1` 跑一次：导出弹窗、国家级联面板的 HTML 会存到
> `lingxing_download/logs/dialog_*.html` / `cascader_*.html`，改定位器直接照着改，不用截图。
> 默认不存 —— 每次 evaluate 几百 KB 再写盘要 1~2 秒，20 个站点就是半分钟。

## 两阶段编排

1. **建任务前快照**：先打开一次导出中心，记下**已存在的编号集合**（`snapshot_ids`）
2. **建任务**：按任务表逐个设置并提交，只记录提交时间，不等待
   - **同一页面（`page_key` 相同）只加载一次**：Listing 的十几个国家站都是 `/erp/listing`，
     第一个任务负责打开页面，后续任务只清掉残留浮层（`dismiss_overlays`）再重设筛选，
     省掉 N 次整页加载
3. **等生成**：打开 `https://erp.lingxing.com/erp/muser-v3/downloadCenter` **一次**，之后每轮点
   右上角的表格**刷新按钮**重新拉数据（点不到才退回整页 `goto`，日志会打印用的是哪种）；
   本批任务按「编号不在快照里」的**差集**识别（列表已生成好的老任务不会干扰），
   全部变为已完成才往下走；有失败任务立即报错。每轮打印
   `第 N 轮: 列表 X 行/有效 Y 行 → 本批 A/B 条, 就绪 C, 失败 D`，行数/状态有变化时附每行明细
4. **对号**：导出中心的报告名称会重复（两次 Listing 都叫 `Listing20261203`），所以用**编号**认，
   再按 **编号升序 = 提交顺序** 与任务一一配对（页面是倒序显示的，必须排一次）
   - 兜底：快照拿不到（空列表/表头没匹配上）时，退回「添加时间 ≥ 本次开始时间 - 60 秒」过滤
5. **下载**：逐个点「下载」，`expect_download` 接管，文件名走 `Task.file_stem()`
   （`产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU.xlsx` / `Listing US+DE.xlsx`），
   同名自动加 `(1)(2)`
6. **记录**：清单写进 `logs/tasks_<时间>.json`，结构固定为
   `生成时间 / 日期范围{start,end} / 任务配置{任务名: {page,countries,dim,currency,granularity,use_date_range}} / 结果[]`。
   只有「结果」也能读（旧格式是纯列表），但补下载就差文件名信息
7. **汇总**：终端打印每个任务的文件绝对路径；运行日志写 `logs/batch_*.log`

### 先建任务、后补下载

```
--submit-only  建完任务就退出：认领编号(snapshot 差集) → 写清单 → 打印 任务名=编号
--from-manifest logs/tasks_xxx.json
               读清单 → 跳过「已下载」→ 按编号逐个下载 → 结果合并后另存新清单
```

- `--submit-only` 只等编号出现在导出中心（最多 3 次、每次间隔 5 秒），不等生成
- 认不到编号的任务在清单里记「未生成」，`--from-manifest` 会跳过并提示（没有编号只能重建）
- 补下载时若清单里没有日期段（旧文件），可临时加 `--start/--end` 覆盖文件名日期
- 两个参数不能同时用；`--from-manifest` 也吃 `--download-dir/--profile-dir/--headless/--slow`

## 下载目录

默认读本机 Chrome `Preferences` 里的 `download.default_directory`，读不到用 `~/Downloads`。
想固定到别处：`--download-dir "D:/Download"`。

## 页面改版 / 找不到元素

1. 先跑 `--probe <页面>`，把可见元素 dump 成 `probe_<页面>_<时间>.txt`
2. 按 dump 结果改 `config.py` 的 `TEXT`（按钮/勾选文案）或 `COUNTRY_ALIASES`（国家文案）
3. 结构变化大时改 `pages/base.py` 的定位封装；页面级流程在 `pages/listing.py` / `pages/performance.py`

`--manual` 适合第一次跑：自动设置完停下来，人工修好后回车继续。

### 国家级联的坑（2026-12-03 实测）

- 面板顶层只有 9 项：`全选 / 北美洲 / 欧洲 / 印度 / 日本 / 澳洲 / 阿联酋 / 新加坡 / 沙特阿拉伯`，
  没有「南美洲」——**巴西在北美洲组里**。
- hover 另一个父节点（北美洲 ↔ 欧洲）时，后续列是被**替换**的，不是新增列，
  所以判断「展开成功」不能看 `ul.el-cascader-menu__list` 的列数变多，必须 **hover 后直接查目标 label**。
  旧逻辑靠列数，导致欧洲整组（英/德/法/意/西/荷/瑞典/波兰/比利时/爱尔兰/土耳其/埃及）全部选不出来。
- **不要点父节点的箭头**：会把整组勾上，再取消父节点又会连已勾好的子项一起取消。只用 hover 展开。
- 节点文案以「澳洲」为准，写「澳大利亚」匹配不到（`COUNTRY_ALIASES` 两个都收了）。

## 目录结构

```
lingxing_download/
├── main.py          # CLI 入口
├── runner.py        # 两阶段编排 + 日志 + 结果汇总
├── config.py        # 地址 / 任务表 / 国家别名 / 页面文案
├── browser.py       # 本机 Chrome 启动、profile 复制、登录等待、下载目录
├── export_center.py # 导出中心: 记录编号 → 等生成 → 按提交顺序下载并重命名
├── timing.py        # 分段计时: 每步耗时进日志, 结束按总耗时降序汇总
├── probe.py         # 页面元素探测 + 定位自检
├── ui/              # 定位与控件操作(改版只动这层)
│   ├── common.py      # XPATH 表、按文案找元素、HTML 落盘
│   ├── waits.py       # 打开页面、等 loading/表格/面板/弹窗
│   ├── country.py     # 国家级联(全选/悬停展开/校验数量)
│   ├── export_dialog.py # 导出弹窗(按页面数据导出/字段全选/点导出)
│   ├── date.py        # 日期范围
│   ├── export_config.py # 导出弹窗内配置(维度/国家/币种/粒度/日期)
│   ├── table.py       # 分页「共 N 条」读数 + 等筛选生效(0 条跳过用)
│   └── toolbar.py     # 导出图标、重置、tab、下拉
├── pages/
│   ├── listing.py     # Listing 页流程
│   └── performance.py # 产品表现页流程
├── .chrome-profile/ # 专用登录态(不进版本库)
└── logs/            # 运行日志 + 弹窗/级联 HTML + 任务编号清单(不进版本库)
```

## 导出中心实测结构（2026-12-03）

**是 `vxe-table`，不是 `el-table`**，且表体异步渲染：

```html
<div class="vxe-table">
  <table class="vxe-table--header"><thead><tr><th>编号</th>…<th>操作</th></tr></thead></table>
  <table class="vxe-table--body"><tbody>
    <tr class="vxe-body--row"><td class="vxe-body--column">2128424331446239233</td>…</tr>
  </tbody></table>
</div>
```

列：`编号 | 报告名称 | 报告日期范围 | 添加时间 | 生成时间 | 类型 | 状态 | (空) | 操作 | (空)`，
编号是 19 位雪花 ID，状态「已完成」即出现「下载」按钮。

两个坑（就是这个 `0/2` 的根因）：

1. 选择器写成 `.el-table__row` 命中 0 条 —— 必须用 `.vxe-table--body tr.vxe-body--row`
2. `page.goto` 后 `wait_idle`（只等 `.el-loading-mask`）立刻扫描仍是 0 行 ——
   vxe 表体要几秒后才渲染，必须 `wait_for` 首行可见（`_wait_rows`，最长等 30 秒）

## 识别不到任务（日志一直 `0/2`）怎么查

`0/2` 表示**导出中心列表没被认成模板任务**，不等于下载失败。逐层排查：

1. `--center-dump`：看「等待」和「原始行数」
   - `等待: 等首行超时 30s` 且原始 0 行 → 表格没渲染或定位器没命中（页面改版），
     按 `--probe download_center` 的结果改 `ROW_SELECTORS`
   - 原始有行、有效 0 行 → 行不可见或 `inner_text` 为空
   - 有有效行但编号不是纯数字 → 「编号」列没匹配上，检查表头文案是否变了（`HEADER_ALIASES`）
2. 看每轮打印的 `本批 A/B 条`：`A=0` 且列表里有本批任务 → 快照里已经包含该编号
   （说明任务是在快照之前建的，属于老任务），或者时间过滤把行筛掉了（时区/列错位）
3. 任务确实已在导出中心生成好：直接用 `--download-ids "任务名=编号"` 下载，不走识别

> **程序不会扫描下载目录去认领文件**。`D:\Download` 里已有同名 xlsx（手动下的、或上次跑下的）与
> 本批任务无关；重跑会重新下载并生成 `xxx(1).xlsx`。只要文件名合规，直接拿来用即可。

## 执行速度

**结论（2026-12-04 实测）：单站点建任务 40 秒 → 16 秒，20 站点整批 14 分钟 → 预估 5.5 分钟。**

| 指标 | 优化前 | 优化后 |
| --- | --- | --- |
| 建任务（首站，含页面加载） | 42.4s | 24.5s |
| 建任务（复用后的边际成本） | ~40s | **16s** |
| 选国家 | 19.3s | 5.9s |
| 导出弹窗处理 | 8.7s | 1.6s |
| 打开导出弹窗 | 5.3s | 0.8s |
| 重置筛选 | 2.3s | 0.8s |

### 第一轮：结构层面的重复动作

| 优化 | 做法 | 日志怎么确认 |
| --- | --- | --- |
| 同页复用 | 第一个任务打开页面，后续同 `page_key` 任务跳过 `open_page`，只清残留浮层 | `[建任务] xxx 复用已打开的页面` |
| 砍掉重置等待 | 重置后只读基准值，不等总数稳定；变化校验带 15 秒宽限期 | `[步骤] xxx 筛选结果` 前的空档变短 |
| 轮询不整页跳转 | 导出中心只 `goto` 一次，之后点右上角刷新按钮 | `[导出中心] 后续轮询刷新方式: 按钮 / 整页刷新` |

### 第二轮：每次往返都要钱

20 站点的耗时明细显示，慢的不是网络请求，而是 Playwright 的逐元素往返
（每次 `count()` / `is_visible()` / `inner_text()` 都是一次 CDP 往返），以及全页 XPath 扫描：

| 改动 | 之前 | 之后 |
| --- | --- | --- |
| XPATH 表里纯属性/class 项改 CSS（`:text-is` 替代 `normalize-space`） | 国家-打开面板 6.7s | 0.3s |
| `selected_tags` 改 `evaluate_all` 一次取全部 | 国家-读标签校验 3.8s | 0.02s |
| `save_html` 默认关闭（`LX_SAVE_HTML=1` 才存） | 每次 1~2s 写几百 KB | 0 |
| `safe_click` 超时 8s → 2.5s（被 tooltip 挡住时直接 force） | 国家-确认 3.6s | 0.8s |
| `COUNTRY_GROUP` 先展开目标分组，不再遍历 9 个父节点 | 国家-定位节点 3.8s | 0.5~1.5s |
| 点导出后固定等待 700ms → 300ms、菜单兜底 1.2s → 0.4s | 打开导出弹窗 5.3s | 0.8s |

每步耗时看日志里的 `[耗时] 步骤名: 1.2s`（`timing.timed`），跑完打印
`===== 耗时汇总 =====`，按总耗时降序（同名累加标 `xN`）。失败退出也会打印。

### 产品表现：生成时间由**粒度**决定，不是脚本慢

单独跑 4 个任务（US/DE/AU，2026-12-04 13:54 实测）：

| 任务 | 粒度 | 建任务 | 生成 |
| --- | --- | --- | --- |
| product_performance_msku_month | 月 | 18s | 5~8 分钟完成 |
| product_performance_msku_all | 总 | 18s | 5~8 分钟完成 |
| product_performance_asin_day | 日 | 18.9s | **15 分钟仍未完成** |
| product_performance_msku_day | 日 | 18s | **15 分钟仍未完成** |

规律：**日粒度 × 30 天 × 3 国家 × 全部 ASIN/MSKU 数据量最大，领星要跑 15 分钟以上**；
月/总粒度几分钟就好。而且领星不按提交顺序生成，先好的往往是粒度粗的那两个。

- 建任务侧 18~19 秒/个，其中弹窗配置约 10 秒（3 个国家逐个勾选 + 4 个下拉）
- 超时后已就绪的先下载，未就绪的记 `[未生成]`，并打印
  `--download-ids "任务=编号"` 供生成完直接补下载（实测 15 分钟时那一行还没有「下载」按钮）
- 建议：日粒度任务单独跑、`--timeout 2400`，别和 Listing 批次挤在一起

### 还没做

- 下载阶段每个任务仍 `goto` 一次导出中心（20 个任务约 1 分钟）；改成"进一次页面逐行点下载"
  要先解决分页/虚拟滚动
- 产品表现弹窗每次下拉约 1.5 秒（`_pick_option` 的 500ms + 400ms 固定等待），4 个下拉累积 6 秒
- 多 context 并行：同账号同域，风控和互相干扰的风险大于收益

> 首次验证看两行日志：`复用已打开的页面`（同页复用生效）、
> `后续轮询刷新方式`（「整页刷新」说明刷新按钮没命中，按 `--center-dump` 改 `REFRESH_SEL`）。

## 稳定性踩坑（2026-12-04 实测）

20 站点 + 产品表现跑批暴露的三个坑，每个都会让单个站点直接失败：

1. **提交通知文案不唯一**：正常是「导出文件准备中」，同一筛选重复导出时领星直接给
   「导出文件准备**完毕**」。只认前者会把已经提交成功（编号都出来了）的任务判成失败
   （`listing_tr` 就是这样）。现在只认前缀「导出文件准备」，并用
   `SUBMIT_NOISE_WORDS` 排掉页面上「调价队列 / 刊登队列」这类无关提示。
2. **点了导出但弹窗没出现**：偶发一次点击没生效，等 20 秒后判失败。现在
   `open_export_dialog` 点完等 10 秒没弹窗就再点一次。
3. **重置后的 loading 遮罩**：点「重置」会触发查询并盖一层遮罩，此时点国家触发器点不动。
   现在 `select_countries` 开头先 `wait_idle` 等遮罩消失，`safe_click` 也改成
   「3 秒快失败 → 停 400ms → force 重试」而不是一次定生死。
   修复后 `国家-打开面板` 从 4~6 秒（重试空转）回到 0.3 秒。

> 教训：这类脚本里**所有点击都要有超时**。裸 `loc.click()` 在元素被遮罩挡住时会等满 30 秒
> （Playwright 默认超时），一个站点就白跑了（`listing_uk` 就是这么挂的）。
> 现在统一走 `safe_click`。

## 已知限制

- 首次必须手动登录一次（除非 `--bootstrap-profile` 成功继承了登录态）
- 页面选择器是按领星当前的文案/结构写的，页面改版需要按 `--probe` 结果微调
- 导出中心是 vxe-table：行/表头选择器在 `export_center.py` 的 `ROW_SELECTORS` /
  `HEADER_SELECTORS`，列名在 `HEADER_ALIASES`，状态词在 `READY_WORDS` / `PENDING_WORDS` / `FAILED_WORDS`
- 本批识别依赖「建任务前的编号快照」。如果快照没抓到（空列表），会退回时间过滤，
  此时时区/列错位可能导致认不出，用 `--download-ids` 兜底
- 产品表现不做「0 条跳过」：筛选在弹窗里完成，导出前拿不到「共 N 条」，只有提交后才知道，
  空结果会生成一个 0 行的 xlsx


## 网页用法（F8 接入新仓）

网页应用 id：`lingxing_download`，`template="download"`，默认模式「只建任务」。

1. **选源**：勾选下载分组（可多选，一次登录按顺序建完）：
   - `销量对比-周`：4 个 7 天窗口（当前 / 环比 / 去年同期 / 去年环比，结束日 T-2，全站 MSKU 月粒度 CNY）
   - `销量对比-月`：4 个完整月（上月 / 上上月 / 去年同月 / 去年同月前一月，全站 MSKU CNY）
   - `运营表`：按「ASIN 站点」（默认 `US,JP,MX,AE,SA`）每站 2 份——30 天产品表现 ASIN 日数据 + 同站点 Listing
   - `关系表`：Listing 全站 + 产品表现 MSKU 总 14 天全站 + 销量统计 MSKU 分列 14 天全站
   - `销量统计`：按「销量统计站点」（默认 `US,DE,AU`）一站一份，MSKU 分列 5 天 CNY
2. **预览**：页面选项变化时自动调 `POST /api/apps/lingxing_download/preview` 展示每组会下哪些文件（纯算文件名，不开浏览器、不碰网络）。
3. **建任务（默认「只建任务」）**：5~10 分钟拿到任务编号后退出，清单保存为 `tasks_*.json`（同时复制进输出目录）。浏览器默认「后台(不弹窗)」；首次登录或登录态失效会自动弹窗，也可手动选「显示窗口」。
4. **补下载 / 续传**：等领星导出中心生成好后，在已完成的建任务卡片或「运行记录」详情里点 **「下载」** 按钮（`POST /api/runs/{run_id}/actions/download`），会按清单在原输出目录起一个新的「按清单下载」任务（2~3 分钟）。下载完成后会把合并后的最新状态写回输出目录里的同批 `tasks_*.json`：只要清单里还有未下完（未生成/失败）的条目，任务卡片会继续出现「下载」按钮，可过几分钟再点续传；全部「已下载」后按钮消失，不会重复下载；同一输出目录已有排队/运行中的下载任务时按钮会暂时隐藏，再点返回 409。
5. **串行约束**：同一 ERP 账号 / `.chrome-profile` 全局串行，后端调度器保证同一时间最多只有一个领星导出任务在跑，其余排队。运行期间不要手动关闭自动打开的 Chrome 窗口。

> 路径说明：新仓中包位于 `backend/src/lingxing_download/`；`PROFILE_DIR` / `LOG_DIR` 默认落在新仓自己的数据目录 `backend/state/lingxing/profile` 与 `backend/state/lingxing/logs`（`state/` 已 gitignore，不写老站目录，也不落到 `site-packages`）。首次使用默认 profile 时，若目标目录不存在且老站 `D:\lixingjun\maxtexh自动化\lingxing_download\.chrome-profile` 存在，会只读复制一份老站 profile 过来复用登录态（跳过 Chrome 锁文件，复制失败则忽略、首次手动登录即可）。可用环境变量 `LINGXING_PROFILE_DIR` / `LINGXING_LOG_DIR` 覆盖（空串视为未设置）。命令行运行需在 `backend/` 下执行 `uv run python -m lingxing_download`（环境已安装本包）。
