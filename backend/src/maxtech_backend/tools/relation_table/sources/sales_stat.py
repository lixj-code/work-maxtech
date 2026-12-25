"""销量统计: 领星渠道。分表显示/分列显示是两类导出,各自作为一个匹配规则(便于分规则统计)。

只取维度字段后去重,剔除时间/销量等非维度信息带来的重复。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import SALES_STAT_MAP
from maxtech_backend.tools.relation_table.sources.common import Source, map_site


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """中文站点名映射成代码。"""
    return map_site(frame)


_MAPPING = SALES_STAT_MAP

SOURCE_TABLE = Source(  # 分表显示
    name="销量统计",
    channel="领星",
    patterns=("销量统计-MSKU-分表显示*.xlsx",),
    mapping=_MAPPING,
    prepare=_prepare,
)

SOURCE_COLUMN = Source(  # 分列显示
    name="销量统计",
    channel="领星",
    patterns=("销量统计-MSKU-分列显示*.xlsx",),
    mapping=_MAPPING,
    prepare=_prepare,
)
