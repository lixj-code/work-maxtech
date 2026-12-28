"""运营表的常量与来源定义(纯声明, 不含读写逻辑)。

口径(2026-12-14 定):
- 导出产品-按SKU*.xlsx · sheet「产品」(第 1 行表头): *SKU + 采购成本(CNY) → 产物 sheet「产品成本」
- *仓库物料库存明细*.xlsx · sheet「库存报表」(第 4 行表头):
  SKU + 产品重量(KG) → 产物 sheet「产品重量」
- Listing*.xlsx(一站一个文件, 全部合并)· sheet1:
  国家 MSKU ASIN 父ASIN 店铺 运费 价格 优惠价 评分 → 产物 sheet「Listing」

新增一类来源 = 在 ``SOURCES`` 里加一条(文件名模式 / sheet / 表头行 / 取哪几列),
读写逻辑不用改; 一条来源对应产物里的一张 sheet。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

INPUT_FOLDER = "运营表"  # 工作目录下的子目录名
OUTPUT_PREFIX = "运营表"
SKU = "SKU"  # 产物统一列名


@dataclass(frozen=True)
class Column:
    """一列: 源表列名 → 产物列名(默认同名), ``numeric`` 为真时转数值。"""

    src: str
    out: str = ""
    numeric: bool = False

    @property
    def name(self) -> str:
        return self.out or self.src


@dataclass(frozen=True)
class Source:
    """一类源表 → 产物里一张 sheet。"""

    name: str
    channel: str
    patterns: tuple[str, ...]  # 文件名模式(glob_any 会自动展开 .xls/.csv)
    header: int  # 表头行下标(0 = 第 1 行; 「库存报表」是第 4 行 -> 3)
    columns: tuple[Column, ...]  # 取哪些列, 顺序即产物列顺序
    out_sheet: str  # 产物 sheet 名
    sheet: str = ""  # 源表 sheet 名; 留空 = 第一张
    key: tuple[str, ...] = ()  # 去重键(产物列名); 留空 = 不去重
    blank_drop: tuple[str, ...] = ()  # 这些列为空就丢行(产物列名)
    all_files: bool = False  # True: 合并全部匹配文件(一站一份); False: 只取最新一个

    @property
    def value_cols(self) -> tuple[str, ...]:
        """非键列: 判「同一主键取值是否冲突」用。"""
        return tuple(column.name for column in self.columns if column.name not in self.key)


SOURCES: tuple[Source, ...] = (
    Source(
        name="导出产品-按SKU",
        channel="领星",
        patterns=("导出产品-按SKU*.xlsx",),
        sheet="产品",
        header=0,
        columns=(
            Column("*SKU", SKU),
            Column("采购成本(CNY)", numeric=True),
        ),
        out_sheet="产品成本",
        key=(SKU,),
        blank_drop=(SKU,),
    ),
    Source(
        name="仓库物料库存明细",
        channel="仓库",
        patterns=("*仓库物料库存明细*.xlsx",),
        sheet="库存报表",
        header=3,
        columns=(
            Column(SKU),
            Column("产品重量(KG)", numeric=True),
        ),
        out_sheet="产品重量",
        key=(SKU,),
        blank_drop=(SKU,),
    ),
    Source(
        name="Listing",
        channel="领星",
        # 一站一个文件(Listing US.xlsx / Listing JP.xlsx ...), 全站合并成一张
        patterns=("Listing*.xlsx",),
        header=0,
        columns=(
            Column("国家"),
            Column("MSKU"),
            Column("ASIN"),
            Column("父ASIN"),
            Column("店铺"),
            Column("运费", numeric=True),
            Column("价格", numeric=True),
            Column("优惠价", numeric=True),
            Column("评分", numeric=True),
        ),
        out_sheet="Listing",
        key=("店铺", "国家", "MSKU"),
        blank_drop=("店铺", "MSKU"),
        all_files=True,
    ),
)

PATTERNS: tuple[str, ...] = tuple(
    dict.fromkeys(pattern for source in SOURCES for pattern in source.patterns)
)


def output_name(when: date | None = None) -> str:
    """产物名: ``运营表-2026.12.09.xlsx``(与关系表的日期格式一致)。"""
    day = when or date.today()
    return f"{OUTPUT_PREFIX}-{day:%Y.%m.%d}.xlsx"
