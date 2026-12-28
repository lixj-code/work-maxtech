"""relation_table · 常量与映射: 分组/来源定义、列映射、通用常量(无逻辑)。

输出结构(2026-12-01 定稿): 每个分组一张 sheet,列 = 来源 店铺 站点 ASIN MSKU SKU SPU 品类 品牌;
第一张 sheet「MSKU汇总」是最终结果,列为 店铺&MSKU 站点&MSKU + 8 个数据列。
分组=业务口径(即 sheet 名,如 产品表现),来源=实际文件名;数据列 8 个。
渠道只剩领星(2026-12-01 起移除积加来源),不再进产物。
清洗规则沿用 2026-11-18 定稿版本。
"""

from maxtech_backend.utils.sites import SITE_CODE  # noqa: F401 - 兼容下游从 constants 再导出

# ===== 输出命名(CLI 与网站编排共用) =====
OUTPUT_PREFIX = "relation_table"  # 输出文件名前缀, 自动带当天日期 yyyy.mm.dd
SUMMARY_SHEET = "MSKU汇总"  # 第一张 sheet: 最终结果(组合键 + 8 个数据列)

# 读取后的统一结构: 分组(内部列) + 来源 + 8 个数据列
DATA_COLS: list[str] = ["店铺", "站点", "ASIN", "MSKU", "SKU", "SPU", "品类", "品牌"]
TARGET_COLS: list[str] = ["分组", "来源", *DATA_COLS]

# 分组 sheet 前置的两个组合键列(给 VLOOKUP 用): 列名 -> 与 MSKU 拼接的数据列
PAIR_SEP = "|"
PAIR_COLS: tuple[tuple[str, str], ...] = (("店铺&MSKU", "店铺"), ("站点&MSKU", "站点"))
# 分组 sheet 的列: 分组已体现为 sheet 名, 不再重复一列
DETAIL_COLS: list[str] = [name for name, _ in PAIR_COLS] + ["来源", *DATA_COLS]

MSKU_SEP_PATTERN = (
    r"[,，;；、\n\r]+"  # MSKU 多值分隔符(顿号/逗号/分号/换行);空格不算——MSKU 内部可含空格
)

# ===== 清洗常量(2026-11-18 阶段 2 定稿) =====
PLACEHOLDER = "-"  # 占位符,数据列精确匹配后置空
TOTAL_LABELS = ("合计", "总计", "小计")  # 表尾汇总行标记,MSKU 命中即删行
UNMATCHED = "未匹配"  # 含该字样的站点置空
BRACKET_PATTERN = r"[（(][^（）()]*[)）]"  # 站点去括号及内容,如 US(美) → US

# ===== MSKU 汇总(2026-12-01 定稿: 组合键 + 8 个数据列) =====
SUMMARY_KEY: tuple[str, ...] = ("店铺", "站点", "MSKU")  # 汇总主键,一个 MSKU 一行
SUMMARY_OUT_COLS: tuple[str, ...] = (
    "店铺&MSKU",
    "站点&MSKU",
    "店铺",
    "站点",
    "ASIN",
    "MSKU",
    "SKU",
    "SPU",
    "品类",
    "品牌",
)  # 汇总 sheet 的输出列
# 分组顺序 = 输出 sheet 顺序 = 汇总取值优先级(同主键多行时前面的分组优先)
GROUP_ORDER: tuple[str, ...] = ("Listing", "销量统计", "产品表现", "库存状况报告")

# 中文站点名 -> 站点代码(领星来源的站点列是中文,统一映射;未识别置空)
# 映射表定在 utils/sites.py: 销量对比与美国站点过滤用的必须是同一份, 否则上下游会认成两个站点


# ===== 各来源列映射: 目标列 -> 源列名(None=留空) =====

# 站点列是中文(Listing/销量统计/产品表现),prepare 映射成代码,列名保持「国家」
CN_SITE_MAP: dict[str, str | None] = {
    "店铺": "店铺",
    "站点": "国家",
    "ASIN": "ASIN",
    "MSKU": "MSKU",
    "SKU": "SKU",
    "SPU": None,
    "品类": None,
    "品牌": None,
}
# 销量统计: 品牌同名;品类来自「一级分类」;无 SPU
SALES_STAT_MAP: dict[str, str | None] = {
    **CN_SITE_MAP,
    "SKU": "SKU",
    "品类": "一级分类",
    "品牌": "品牌",
}
# Listing: SPU 直取;品类来自「分类」(与销量统计「一级分类」同值, 2026-12-01 实测 100% 一致);
# 品牌来自「亚马逊品牌」(与「本地品牌」有差异时以亚马逊品牌为准)
LISTING_MAP: dict[str, str | None] = {
    **CN_SITE_MAP,
    "SPU": "SPU",
    "品类": "分类",
    "品牌": "亚马逊品牌",
}
# 库存状况报告(领星组): 结果表第一列「文件名」解析店铺/站点(prepare 注入);MSKU←sku、ASIN←asin
INVENTORY_HEALTH_MAP: dict[str, str | None] = {
    "店铺": "店铺",
    "站点": "站点",
    "ASIN": "asin",
    "MSKU": "sku",
    "SKU": None,
    "SPU": None,
    "品类": None,
    "品牌": None,
}
# 产品表现MSKU: 站点列中文;品类来自「一级分类」;SPU/品牌同名
PERFORMANCE_MAP: dict[str, str | None] = {
    **CN_SITE_MAP,
    "SKU": "SKU",
    "SPU": "SPU",
    "品类": "一级分类",
    "品牌": "品牌",
}
