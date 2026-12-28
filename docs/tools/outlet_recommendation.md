# 奥特莱推荐・操作文档

> 应用 id：`outlet_recommendation`

## 工具用途

* 把各站点的库存状况报告合并产物整理成结果表真正要用的 20 列（17 个源字段 + `国家&sku` / `店铺` / `国家` 三个派生列）

* 只保留 `recommended-action = Create Outlet deal` 的行，其余丢掉

* 只做「挑列 + 归一 + 派生 + 筛行」，不做业务计算；产物按字段字典 20 列同序，前 3 列是派生列

## 前置准备

* 输入：先跑「库存状况报告」工具，得到 `fba_inventory 站点 日期.xlsx`，放进一个文件夹

* 文件名必须保留 `fba_inventory 站点 日期` 两段，站点和日期都从文件名解析；认不出时站点取表内 `marketplace`，再退到文件名

* 本工具的产物文件名含「统一字段」，重跑时会被自动排除

* 同一站点多份文件（不同日期）会上下拼接

* 各站点列数不一样是正常的（US、ES、IT、JP、AU 差好几列），缺的列留空

## 数据处理

### 需要的原始字段

关键列（缺任何一个直接报错）

| `文件名` | `snapshot-date` | `sku` | `recommended-action` |
| --- | --- | --- | --- |

其余输出列（站点没有就留空）

| `fnsku` | `asin` | `currency` | `inv-age-271-to-365-days` | `inv-age-366-to-455-days` | `inv-age-456-plus-days` | `inv-age-365-plus-days` | `estimated-storage-cost-next-month` | `your-price` | `sales-price` | `recommended-sales-price` | `Short term historical days of supply` | `Long term historical days of supply` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |

### 数据处理规则

取数

* 列名按小写、去多余空白比较，空格写法和连字符写法都认

* 同义写法自动归一：`inv-age-356-plus-days` 当 `inv-age-365-plus-days`（清单里的笔误）；旧导出的 `Your price` / `Sales price` / `Estimated storage cost next month` 也认

* 同一字段被多列命中时，取第一列

* 亚马逊新增的列认不出来就记进「未映射列」工作表，不影响输出

筛行

* 只保留 `recommended-action` 等于 `Create Outlet deal` 的行，忽略大小写和首尾空白

* 其余行全部丢弃，不补值、不换算

派生列（字段字典前 3 行，源文件没有）

* `店铺`：`文件名` 第一个 `_` 之前的部分，去掉末尾 3 位区域后缀（`AVO-US-NA` → `AVO-US`），等价结果表 `MID(AF,1,FIND("_")-4)`

* `国家`：`店铺` 末 2 位（`AVO-US` → `US`），等价 `RIGHT(店铺,2)`

* `国家&sku`：`国家` 与 `sku` 用 `|` 拼（`US|SX-AT-SLK-Female03-M-A01`），按字典备注 `国家&"|"&sku`

* 这三列放在输出最前面，`文件名` / `sku` 依次后移到第 4 / 第 6 列

列序

* 20 列顺序照用户字段字典：前 3 列 `国家&sku`、`店铺`、`国家`，然后 `文件名`、`snapshot-date`、`sku`，其余源字段

* `文件名` 是第 4 列、`sku` 是第 6 列：结果表 `$AF2`、`$AH2` 是固定位置引用，粘贴时让「文件名」列对齐 AF 即可

* 站点没有的列输出留空，不补 0、不拆列

* `inv-age-365-plus-days` 不拆成 366-455 / 456-plus；各站点上下拼在一张表里，结果表用 `MATCH` 自己取

输出

* 第一张 `全部站点`：各站点按 US → CA → UK → … 顺序上下拼，20 列，每行自带 `文件名`，可整块复制

* 之后每个站点一张：列序与「全部站点」一致，单站点核对用

* `字段字典`：20 行，`结果列 / 原始列名 / 各站点实际列名 / 备注`；前 3 行是结果表自己算的派生列（`国家&sku`、`店铺`、`国家`），源文件没有对应列

* `未映射列`（只在出现时有）：站点、文件、原始列名

## 运行与结果

* 网页：选「fba_inventory 所在文件夹」，预检列文件数、站点、预计行数和保留行数

* 阶段：逐个文件归一字段并筛行 → 按站点拼接 → 写出

* 产物 `奥特莱推荐-fba_inventory-统一字段.xlsx`；汇总显示站点数、文件数、原始行数、保留行数、未识别列数

* 用法：选中 `全部站点` 从「文件名」列开始整块复制（连表头一起，跳过左边 3 列），粘到结果表 AF 列起；派生 3 列单独复制给 `店铺` / `国家` / `国家&sku` 用；左侧公式按列名 `MATCH` / `XLOOKUP` 取值，不依赖列序

## 常见报错

* 找不到文件：`未找到 fba_inventory*.xlsx 文件`

* 缺关键列：`缺少关键列 [...]`，说明文件不是「库存状况报告」的产物

* 某站点保留 0 行：该站点没有 `Create Outlet deal` 的行，分表为空属正常

* 未映射列不为 0：亚马逊加了新列，补进 `constants.py` 的 `KNOWN_COLS` 后重跑

* 文件名不规范：告警「文件名不含 fba_inventory 站点 日期」，站点会退回 marketplace 或文件名

## 数据缺口

* AU 没有 `recommended-sales-price`、没有短期/长期历史供应天数，依赖它们的判断对 AU 算不出

* AU 的 `estimated-storage-cost-next-month` 源文件全为 0，仓储费高低判断对 AU 失效

* 这些是源数据缺口，工具不编数


新站补充：网页「fba_inventory 所在文件夹」不填时默认读工作目录下的 `奥特莱推荐` 子目录；本应用只做统一字段第一步（阶段 `normalize`，weight=100），人工粘表算完后再用「奥特莱推荐-拆表」应用。

***

口径真源：`backend/src/maxtech_backend/tools/outlet_recommendation/constants.py`（`OUTPUT_COLS`、`KEY_COLS`、`FILTER_VALUE`、`ALIASES`、`KNOWN_COLS`、`FIELD_ROWS`）、`normalize.py`（列归一与筛行）。改口径要同轮改本文。
