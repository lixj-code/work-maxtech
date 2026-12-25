"""Listing: 领星渠道,多文件合并;站点列是中文,映射成代码。

字段最全:ASIN/MSKU/SKU/SPU 直取,品类←分类,品牌←亚马逊品牌(见 constants.LISTING_MAP)。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import LISTING_MAP
from maxtech_backend.tools.relation_table.sources.common import Source, map_site


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """中文站点名映射成代码。"""
    return map_site(frame)


SOURCE = Source(
    name="Listing",
    channel="领星",
    patterns=("Listing*.xlsx",),
    mapping=LISTING_MAP,
    prepare=_prepare,
)
