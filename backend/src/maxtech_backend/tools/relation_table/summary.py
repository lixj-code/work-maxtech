"""MSKU 汇总表(2026-12-01 定稿): 主键 `(店铺, 站点, MSKU)` 唯一,输出组合键 + 8 个数据列。

取值:
1. 合并全部分组明细,按 `GROUP_ORDER` 排出优先级(Listing 最先,库存状况报告最后);
2. 完整行优先: 店铺/站点/ASIN/MSKU 四列都非空的行算完整行,每个主键取优先级最高
   的那一行整行采用(ASIN/SKU/SPU/品类/品牌),保证几个字段同源;
3. 没有完整行时逐列兜底: 每列按优先级取第一个非空值;
4. 回查补空(只补空不覆盖,键为空的行不参与建索引):
   ASIN → 先 (店铺,MSKU) 再 (站点,MSKU);SKU → (站点,MSKU);
   SPU → SKU;品类/品牌 → 先 SKU 再 SPU。
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import (
    DATA_COLS,
    GROUP_ORDER,
    SUMMARY_KEY,
    SUMMARY_OUT_COLS,
)
from maxtech_backend.tools.relation_table.detail import add_pair_columns

KEY = SUMMARY_KEY
# 整行采用/逐列兜底涉及的列(店铺/站点/MSKU 是主键,不参与)
FILL_COLS: tuple[str, ...] = ("ASIN", "SKU", "SPU", "品类", "品牌")
# 完整行判定: 这四列都有值才算"完整数据行"
COMPLETE_COLS: tuple[str, ...] = ("店铺", "站点", "ASIN", "MSKU")
# 回查计划: (键列, 可回查列),按列表顺序依次执行,只补空
LOOKUP_PLAN: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("店铺", "MSKU"), ("ASIN",)),
    (("站点", "MSKU"), ("ASIN", "SKU")),
    (("SKU",), ("SPU",)),
    (("SKU",), ("品类", "品牌")),
    (("SPU",), ("品类", "品牌")),
)


def _prepare(all_df: pd.DataFrame) -> pd.DataFrame:
    """按分组优先级稳定排序 + 数据列空串转 None(供整行判定/GroupBy.first 取非空)。"""
    out = all_df.copy()
    order = {group: index for index, group in enumerate(GROUP_ORDER)}
    out["_p"] = out["分组"].map(order).fillna(len(order))
    out = out.sort_values("_p", kind="stable").drop(columns="_p")
    for col in DATA_COLS:
        out[col] = out[col].where(out[col].astype(str).str.strip().ne(""), None)
    return out


def _pick_complete_rows(data: pd.DataFrame) -> pd.DataFrame:
    """每个主键取优先级最高的那条完整行(整行采用,不逐列挑)。"""
    complete = data[data[list(COMPLETE_COLS)].notna().all(axis=1)]
    picked = complete.drop_duplicates(subset=list(KEY), keep="first")
    return picked[[*KEY, *FILL_COLS]]


def _fill_from(
    base: pd.DataFrame,
    data: pd.DataFrame,
    key_cols: tuple[str, ...],
    fill_cols: tuple[str, ...],
) -> tuple[pd.DataFrame, dict[str, int]]:
    """按 key_cols 回查 fill_cols,只补空不覆盖;返回新表与各列补出数量。"""
    keys = list(key_cols)
    usable = data[data[keys].notna().all(axis=1)]
    if usable.empty or not keys:
        return base, {col: 0 for col in fill_cols}

    lookup = usable.groupby(keys, dropna=False, sort=False)[list(fill_cols)].first().reset_index()
    merged = base.merge(lookup, on=keys, how="left", suffixes=("", "_lk"))
    added: dict[str, int] = {}
    for col in fill_cols:
        fillable = merged[col].isna() & merged[f"{col}_lk"].notna()
        merged[col] = merged[col].fillna(merged[f"{col}_lk"])
        added[col] = int(fillable.sum())
        merged = merged.drop(columns=f"{col}_lk")
    return merged, added


def build_summary(all_df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """构建汇总表,返回 (汇总 DataFrame, 补全统计文本)。"""
    data = _prepare(all_df)

    # 1) 逐列兜底: 每列取优先级最高的第一个非空值
    base = data.groupby(list(KEY), dropna=False, sort=False)[list(FILL_COLS)].first().reset_index()

    # 2) 完整行整行优先: 用完整行的值覆盖,完整行没值的仍保留逐列兜底结果
    picked = _pick_complete_rows(data)
    base = base.merge(picked, on=list(KEY), how="left", suffixes=("", "_row"))
    for col in FILL_COLS:
        base[col] = base[f"{col}_row"].fillna(base[col])
    base = base.drop(columns=[f"{col}_row" for col in FILL_COLS])

    report = [
        f"主键数 {len(base)}",
        f"完整行整行采用 {len(picked)} 个",
        f"无完整行(逐列兜底) {len(base) - len(picked)} 个",
    ]

    # 3) 回查补空
    for key_cols, fill_cols in LOOKUP_PLAN:
        base, added = _fill_from(base, data, key_cols, fill_cols)
        for col, count in added.items():
            if count:
                report.append(f"按「{'、'.join(key_cols)}」回查补出 {col} {count} 个")

    for col in ("ASIN", "SKU", "SPU", "品类", "品牌"):
        report.append(f"{col} 空 {int(base[col].isna().sum())}")

    base = add_pair_columns(base)
    base[list(DATA_COLS)] = base[list(DATA_COLS)].fillna("")
    return base[list(SUMMARY_OUT_COLS)], "\n".join(report)
