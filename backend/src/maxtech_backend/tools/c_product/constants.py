"""C类产品的常量与口径(纯声明, 不含读写逻辑)。

口径对齐参考脚本 ``F:\\Lixingjun\\code_code\\maxtech-tools\\c类产品.py``(2026-12-15 核):
- 输入: 各站点库存表 ``*库存-*.xlsx``(US1库存-12.15（汇总）.xlsx / EU库存-12.14.xlsx …)
- 读 sheet「库存监测」, 表头在第 1 行, 只取 ``MSKU`` 与 ``分类`` 两列
- ``MSKU`` 为空的行丢掉; ``分类`` 文本里含 ``C``(现网取值 CZ / CX / CY)算 C 类
- 产物只有一张 sheet「c类产品汇总」, 列顺序固定: 站点 / 分类 / MSKU

站点代号取文件名前缀(``US1库存-…`` → ``US``), 与「库存表汇总」用同一套规则。
"""

from __future__ import annotations

from datetime import date

INPUT_FOLDER = "C类产品"  # 工作目录下的子目录名
PATTERN = "*库存-*.xlsx"  # 各站点库存表
SHEET_NAME = "库存监测"
HEADER_ROW = 0  # 表头在第 1 行

MSKU_COLUMN = "MSKU"
CATEGORY_COLUMN = "分类"
CATEGORY_KEYWORD = "C"  # 「分类」里含这个字样的行算 C 类

OUT_SHEET = "c类产品汇总"
OUTPUT_PREFIX = "C类产品"
OUTPUT_COLUMNS: tuple[str, ...] = ("站点", "分类", "MSKU")

# 参考脚本写死的九个站点: 缺哪个只在预检/日志里点名, 不影响其余站点出结果
SITE_ORDER: tuple[str, ...] = ("US", "UK", "CA", "EU", "SA", "AE", "AU", "JP", "MX")


def output_name(when: date | None = None) -> str:
    """产物名: ``C类产品-2026.12.15.xlsx``(与运营表、关系表的日期格式一致)。"""
    day = when or date.today()
    return f"{OUTPUT_PREFIX}-{day:%Y.%m.%d}.xlsx"
