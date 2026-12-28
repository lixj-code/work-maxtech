"""奥特莱推荐 · 统一字段定义(只保留结果表真正要用的列, 其他工具也可直接 import)。

口径来源: 用户 2026-12-08 给的「结果列 → 原始列名 → 各站点」清单
(``D:\\Download\\奥特莱推荐-fba_inventory-统一字段.xlsx`` 的 Sheet1)。

三条规则
--------
1. 只输出结果表要用的列(见 ``OUTPUT_COLS``), 不再输出亚马逊原表的全部 100+ 列;
2. 列序照用户字段字典: 前 3 列是派生的 ``国家&sku`` / ``店铺`` / ``国家``,
   之后才是 ``文件名`` / ``snapshot-date`` / ``sku``
   (结果表 ``$AF``/``$AH`` 是固定位置引用, 粘贴时从 ``文件名`` 那一列开始对齐即可);
3. ``recommended-action`` 只保留 ``Create Outlet deal`` 的行, 其余行丢弃(见 ``FILTER_VALUE``)。
"""

from __future__ import annotations

PATTERN = "fba_inventory*.xlsx"  # 输入: 库存状况报告的合并产物
OUTPUT_NAME = "奥特莱推荐-fba_inventory-统一字段.xlsx"
COMBINED_SHEET = "全部站点"  # 第一张表: 各站点汇总成一份, 直接整块粘贴
DICT_SHEET = "字段字典"
UNMAPPED_SHEET = "未映射列"

# ===== 输出列(17 个源列 + 3 个派生列, 共 20 列; 前 3 列是结果表固定位置引用) =====
SOURCE_COLS: list[str] = [
    "文件名",
    "snapshot-date",
    "sku",
    "fnsku",
    "asin",
    "currency",
    # 270+ 的 4 个明细列
    "inv-age-271-to-365-days",
    "inv-age-366-to-455-days",
    "inv-age-456-plus-days",
    "inv-age-365-plus-days",
    "recommended-action",
    "estimated-storage-cost-next-month",
    "your-price",
    "sales-price",
    "recommended-sales-price",
    "Short term historical days of supply",
    "Long term historical days of supply",
]

# 用户字段字典前 3 行的派生列(源文件没有对应列, 由 `文件名` + `sku` 算出来)
DERIVED_COLS: tuple[str, ...] = ("国家&sku", "店铺", "国家")
KEY_SEP = "|"  # 字典备注写的是 国家&"|"&sku

# 派生列放最前面: 与用户字段字典的 20 行同序(前 3 行就是这三列)
OUTPUT_COLS: list[str] = [*DERIVED_COLS, *SOURCE_COLS]

KEY_COLS: tuple[str, ...] = ("文件名", "snapshot-date", "sku")

# 只保留该取值的行; 筛选列缺失时直接报错
FILTER_COL = "recommended-action"
FILTER_VALUE = "Create Outlet deal"

# ===== 字段字典行: 结果列 / 原始列名 / 备注 / 是否派生列(不查源文件) =====
# 以用户 2026-12-08 在产物「字段字典」表上改定的 20 行为准, 顺序照抄。
# 前 3 行是结果表自己算出来的派生列(从 `文件名` 提取), 源 fba_inventory 里没有对应列;
# 输出时这 3 列放在最前面(与字典行序一致), `文件名` / `sku` 依次后移到第 4 / 第 6 列。
FIELD_ROWS: tuple[tuple[str, str, str, bool], ...] = (
    ("国家&sku", "", '国家&"|"&sku', True),
    ("店铺", "店铺", "文件名提取", True),
    ("国家", "国家", "文件名提取", True),
    ("文件名", "文件名", "", False),
    ("snapshot-date", "snapshot-date", "", False),
    ("sku", "sku", "", False),
    ("fnsku", "fnsku", "", False),
    ("asin", "asin", "", False),
    ("currency", "currency", "", False),
    ("270+", "inv-age-271-to-365-days", "", False),
    ("270+", "inv-age-366-to-455-days", "", False),
    ("270+", "inv-age-456-plus-days", "", False),
    ("270+", "inv-age-365-plus-days", "", False),
    ("recommended-action", "recommended-action", "只保留 Create Outlet deal 的行", False),
    ("预估总仓储费，含仓储罚金", "estimated-storage-cost-next-month", "", False),
    ("你的价格", "your-price", "", False),
    ("销售价格", "sales-price", "", False),
    ("推荐销售价格", "recommended-sales-price", "", False),
    ("短期历史供应天数", "Short term historical days of supply", "", False),
    ("长期历史供应天数", "Long term historical days of supply", "", False),
)

# ===== 亚马逊原报告已知列(用于识别「新出现的列」; 不在这里的原始列会被告警) =====
KNOWN_COLS: tuple[str, ...] = (
    "文件名",
    "snapshot-date",
    "sku",
    "fnsku",
    "asin",
    "product-name",
    "condition",
    "available",
    "fc-transfer",
    "pending-removal-quantity",
    "inv-age-0-to-90-days",
    "inv-age-91-to-180-days",
    "inv-age-181-to-270-days",
    "inv-age-271-to-365-days",
    "inv-age-366-to-455-days",
    "inv-age-456-plus-days",
    "inv-age-365-plus-days",
    "currency",
    "units-shipped-t7",
    "units-shipped-t30",
    "units-shipped-t60",
    "units-shipped-t90",
    "alert",
    "your-price",
    "sales-price",
    "lowest-price-new-plus-shipping",
    "lowest-price-used",
    "recommended-action",
    "healthy-inventory-level",
    "recommended-sales-price",
    "recommended-sale-duration-days",
    "recommended-removal-quantity",
    "estimated-cost-savings-of-recommended-actions",
    "sell-through",
    "item-volume",
    "volume-unit-measurement",
    "storage-type",
    "storage-volume",
    "marketplace",
    "product-group",
    "sales-rank",
    "days-of-supply",
    "estimated-excess-quantity",
    "weeks-of-cover",
    "weeks-of-cover-t30",
    "weeks-of-cover-t90",
    "weeks-of-cover-estimated-excess-quantity",
    "featuredoffer-price",
    "sales-shipped-last-7-days",
    "sales-shipped-last-30-days",
    "sales-shipped-last-60-days",
    "sales-shipped-last-90-days",
    "inv-age-0-to-30-days",
    "inv-age-31-to-60-days",
    "inv-age-61-to-90-days",
    "inv-age-181-to-330-days",
    "inv-age-331-to-365-days",
    "estimated-storage-cost-next-month",
    "inbound-quantity",
    "inbound-working",
    "inbound-shipped",
    "inbound-received",
    "no-sale-last-6-months",
    "Total Reserved Quantity",
    "unfulfillable-quantity",
    "quantity-to-be-charged-ais-181-210-days",
    "estimated-ais-181-210-days",
    "quantity-to-be-charged-ais-211-240-days",
    "estimated-ais-211-240-days",
    "quantity-to-be-charged-ais-241-270-days",
    "estimated-ais-241-270-days",
    "quantity-to-be-charged-ais-271-300-days",
    "estimated-ais-271-300-days",
    "quantity-to-be-charged-ais-301-330-days",
    "estimated-ais-301-330-days",
    "quantity-to-be-charged-ais-331-365-days",
    "estimated-ais-331-365-days",
    "quantity-to-be-charged-ais-366-455-days",
    "estimated-ais-366-455-days",
    "quantity-to-be-charged-ais-456-plus-days",
    "estimated-ais-456-plus-days",
    "quantity-to-be-charged-ais-365-plus-days",
    "estimated-ais-365-plus-days",
    "historical-days-of-supply",
    "fba-minimum-inventory-level",
    "fba-inventory-level-health-status",
    "Projected low stock date",
    "Projected low stock - Root cause",
    "Recommended ship-in quantity",
    "Recommended ship-in date",
    "Last updated date for Historical Days of Supply",
    "Exempted from Low-Inventory-Level fee?",
    "Low-Inventory-Level fee applied in current week?",
    "Short term historical days of supply",
    "Long term historical days of supply",
    "Inventory age snapshot date",
    "Inventory Supply at FBA",
    "Reserved FC Processing",
    "Reserved Customer Order",
    "Reserved Staging",
    "Total Days of Supply (including units from open shipments)",
    "supplier",
    "is-seasonal-in-next-3-months",
    "season-name",
    "season-start-date",
    "season-end-date",
    "Fulfillment Service and Programs",
    "recommended-order-quantity",
    "recommended-order-date",
)

# ===== 同义列名: 统一字段 -> 各站点/旧版本/清单里的写法 =====
ALIASES: dict[str, tuple[str, ...]] = {
    "healthy-inventory-level": ("DEPRECATED healthy-inventory-level",),
    "Exempted from Low-Inventory-Level fee?": ("Exempted from Low-Inventory cost coverage fee?",),
    "Low-Inventory-Level fee applied in current week?": (
        "Low-Inventory cost coverage fee applied in current week?",
    ),
    # 用户清单里把 365 写成 356, 兼容这个写法
    "inv-age-365-plus-days": ("inv-age-365-plus-days", "inv-age-356-plus-days"),
}

# 站点展示顺序(汇总表、分表、字典的列都按这个排)
SITE_ORDER: tuple[str, ...] = (
    "US",
    "CA",
    "UK",
    "DE",
    "ES",
    "IT",
    "FR",
    "JP",
    "AU",
    "NL",
    "SE",
    "PL",
    "BE",
    "MX",
    "AE",
    "SA",
    "BR",
    "TR",
    "IE",
    "IN",
)
