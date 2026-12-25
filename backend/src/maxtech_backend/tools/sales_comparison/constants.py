"""销量对比的文件与工作表命名。

CLI(``index.py``)、编排层(``pipeline.py``)、网站声明(``web/apps/*.py``)
三处共用, 改名只动这里。两套数据源的 pattern/sheet 见 ``adapters.JIJIA/LINGXING``。
"""

from __future__ import annotations

RELATION_PATTERN = "关系表-*.xlsx"  # 人工维护的关系表, 输入目录里必须恰好一份(多份要求指定)
RELATION_SHEET = "关系表"
RESULT_NAME = "销量对比-结果.xlsx"
DUMP_NAME = "销量对比-匹配明细.xlsx"
LEGACY_PATTERN = "relation_table-*.xlsx"  # 「合表成关系表」的产物, 误选时只提示不读取
FORMATS = (".xlsx", ".xls", ".csv")
