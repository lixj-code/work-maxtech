"""库存状况报告(领星组): fba_inventory_health_report 的结果表, 目前由用户手动放入。

结果表第一列「文件名」是原始导出文件名(如 ``AME-US-NA_库存状况报告_...``),
从中解析 店铺(前两段 ``AME-US``)与站点(第二段 ``US``); MSKU 取 ``sku`` 列, ASIN 取 ``asin`` 列。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import INVENTORY_HEALTH_MAP
from maxtech_backend.tools.relation_table.sources.common import Source


def _prepare(frame: pd.DataFrame) -> pd.DataFrame:
    """从「文件名」列解析 店铺/站点: AME-US-NA_... -> 店铺 AME-US, 站点 US。"""
    if "文件名" not in frame.columns:
        raise ValueError(f"缺少列:文件名,实际包含 {list(frame.columns)}")
    if frame.empty:
        return frame.assign(店铺="", 站点="")
    prefix = frame["文件名"].fillna("").astype(str).str.split("_", n=1).str[0]
    parts = prefix.str.split("-", expand=True)
    shop = parts[0].str.strip()
    site = parts[1].str.strip() if parts.shape[1] > 1 else pd.Series("", index=frame.index)
    # 店铺与关系表其他来源同口径(店铺-站点), 如 AME-US; 无站点时只保留店铺
    shop_full = shop.where(site.eq(""), shop + "-" + site)
    return frame.assign(店铺=shop_full, 站点=site)


SOURCE = Source(
    name="库存状况报告",
    channel="领星",  # 亚马逊原报告经「库存状况报告」应用合并, 业务上归领星组
    patterns=("fba_inventory*.xlsx",),
    mapping=INVENTORY_HEALTH_MAP,
    prepare=_prepare,
)
