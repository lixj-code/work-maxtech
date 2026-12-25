"""组合键列与分组明细 sheet 的最终形态。

「店铺&MSKU」「站点&MSKU」两列只服务产物(方便在 Excel 里按组合键 VLOOKUP),
不参与清洗、去重与汇总,所以放在写出前计算。MSKU汇总 与分组明细共用同一套拼法。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import DETAIL_COLS, PAIR_COLS, PAIR_SEP


def _pair(frame: pd.DataFrame, key: str) -> pd.Series:
    """``key|MSKU``;key 或 MSKU 为空时整列留空,不产出「|MSKU」这类半截值。"""
    left = frame[key].fillna("").astype(str).str.strip()
    msku = frame["MSKU"].fillna("").astype(str).str.strip()
    return (left + PAIR_SEP + msku).where(left.ne("") & msku.ne(""), "")


def add_pair_columns(frame: pd.DataFrame) -> pd.DataFrame:
    """补「店铺&MSKU」「站点&MSKU」两列,返回新表(不改原表)。"""
    out = frame.copy()
    for name, key in PAIR_COLS:
        out[name] = _pair(out, key)
    return out


def build_detail(frame: pd.DataFrame) -> pd.DataFrame:
    """给一个分组的明细补齐组合键列,返回 DETAIL_COLS 顺序的新表(不改原表)。"""
    return add_pair_columns(frame)[list(DETAIL_COLS)]
