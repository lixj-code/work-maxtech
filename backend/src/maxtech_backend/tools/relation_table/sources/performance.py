"""产品表现: 领星渠道;站点中文映射,MSKU/SKU 多值按位置配对拆行。

导出为「产品表现MSKU*」版本(一行一 MSKU),单值行为主,多值行需拆成一行一组合。
领星导出中心手工下载叫「产品表现MSKU…」,本工具站点自动导出叫「产品表现 MSKU …」,
两种命名都认。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import PERFORMANCE_MAP
from maxtech_backend.tools.relation_table.sources.common import Source, explode_msku_sku, map_site


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """站点映射成代码;MSKU/SKU 多值按位置配对拆行(单值行不受影响)。"""
    return explode_msku_sku(map_site(frame))


SOURCE = Source(
    name="产品表现",
    channel="领星",
    patterns=("产品表现MSKU*.xlsx", "产品表现 MSKU*.xlsx"),
    mapping=PERFORMANCE_MAP,
    prepare=_prepare,
)
