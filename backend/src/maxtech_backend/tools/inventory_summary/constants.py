"""库存表汇总的常量与列定义。

口径来源: ``docs/库存表汇总-任务计划.md`` 与参考产物
``D:\\Download\\库存表处理-2026年12月7日.xlsx`` (2026-12-08 核实)。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

INPUT_FOLDER = "库存表汇总"
# 站点文件名: US1库存-12.7（汇总）.xlsx / JP库存-12.1.xlsx ...
PATTERN = "*库存-*.xlsx"
SHEET_NAME = "库存监测"
OUTPUT_PREFIX = "库存表汇总"
# 全部站点合到一张表; 固定放在第一张 sheet, 前面加一列「站点」区分来源
MERGED_SHEET_NAME = "合并"
HEADER_ROW = 1

# 参考产物的 sheet 顺序; 未列出的站点按字母序追加在后面
SITE_ORDER = ("US", "JP", "AE", "SA", "MX")

# 运营栏出现这些值时不进汇总表(其它品牌/停售状态)。
# 这是从参考产物反推的口径, 网页槽位「排除运营」可改。
EXCLUDE_OPERATORS = ("毛烨程", "冯馨瑶", "陈慧玲", "停售", "不在售", "暂停")

COLUMN_WIDTH = 15.7


@dataclass(frozen=True)
class Column:
    """一列输出字段: 表头取源表原文, 别名用于各站点表头不一致时定位。"""

    field: str
    aliases: tuple[str, ...]


COLUMNS: tuple[Column, ...] = (
    Column("asin", ("(Child)ASIN", "(Child) ASIN")),
    Column("category", ("品类",)),
    Column("product_code", ("产品编码", "产品编号")),
    Column("sku", ("SKU",)),
    Column("msku", ("MSKU",)),
    Column("fulfillable", ("fulfillable", "T_fulfillable")),
    Column("sales_30d", ("30d销量",)),
    Column("sales_7d", ("7d日均销量", "7d销量日均销量")),
    Column("sales_weighted", ("加权日均销量",)),
    Column("sales_1d", ("1d日销量", "1d销量")),
    Column("operator", ("运营",)),
)

FIELD_LABELS = {
    "asin": "ASIN",
    "category": "品类",
    "product_code": "产品编码",
    "sku": "SKU",
    "msku": "MSKU",
    "fulfillable": "fulfillable",
    "sales_30d": "30d销量",
    "sales_7d": "7d日均销量",
    "sales_weighted": "加权日均销量",
    "sales_1d": "1d日销量",
    "operator": "运营",
}


def norm_header(text: object) -> str:
    """表头比较口径: 去首尾空格、去全部空格(US 是「(Child) ASIN」)。"""
    return str(text or "").strip().replace(" ", "")


def parse_operators(text: object) -> tuple[str, ...]:
    """把「毛烨程,冯馨瑶」这类槽位值切成元组; 空值回落默认黑名单。"""
    raw = str(text or "").strip()
    if not raw:
        return EXCLUDE_OPERATORS
    parts = [item.strip() for item in raw.replace("，", ",").replace("、", ",").split(",")]
    return tuple(part for part in parts if part)


def output_name(when: date | None = None) -> str:
    """产物名: ``库存表汇总-2026年12月8日.xlsx``(与参考产物的命名习惯一致)。"""
    day = when or date.today()
    return f"{OUTPUT_PREFIX}-{day.year}年{day.month}月{day.day}日.xlsx"
