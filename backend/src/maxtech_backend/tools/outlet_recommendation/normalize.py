"""奥特莱推荐 · fba_inventory 统一字段(读一个合并产物 → 结果表要用的 20 列)。

只做字段归一与筛选, 不做业务计算:
- 列名按 ``constants.ALIASES`` 归一(忽略大小写与多余空白, 空格写法/连字符写法都认);
- 只输出 ``OUTPUT_COLS`` 这 20 列, 站点缺的列留空;
- 末尾 3 个派生列按结果表公式的算法算: ``店铺``/``国家`` 从 ``文件名`` 提取,
  ``国家&sku`` 拼接(输出排在最前);
- ``recommended-action`` 只留 ``Create Outlet deal`` 的行, 其余丢弃;
- 亚马逊原表里的已知列但结果表不用的, 直接不带出; 认不出来的新列记下来交给调用方告警。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from maxtech_backend.tools.outlet_recommendation.constants import (
    ALIASES,
    FILTER_COL,
    FILTER_VALUE,
    KEY_COLS,
    KEY_SEP,
    KNOWN_COLS,
    OUTPUT_COLS,
    SOURCE_COLS,
)

_SITE_RE = re.compile(r"fba_inventory\s+([A-Za-z]{2})\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)


def split_store_country(filename: object) -> tuple[str, str]:
    """从 ``AVO-US-NA_库存状况报告_...`` 取 ``(店铺, 国家)``。

    结果表公式是 ``店铺 = MID(AF,1,FIND("_")-4)``、``国家 = RIGHT(店铺,2)``, 即:
    取第一个 ``_`` 之前的部分, 去掉末尾 3 位的区域后缀(-NA / -EU / -AU ...) → 店铺,
    再取店铺末 2 位 → 国家。
    文件名尾部没有区域后缀时退化成「去掉末 3 位」的老算法, 保证跟结果表算出来的一致。
    """
    stem = str(filename or "").split("_", 1)[0].strip()
    parts = [part for part in stem.split("-") if part]
    if len(parts) >= 3:
        return "-".join(parts[:-1]), parts[-2].upper()
    if len(parts) == 2:
        return parts[0], parts[1][:2].upper()
    return (stem[:-4] if len(stem) > 4 else stem), stem[-2:].upper()


def add_derived(frame: pd.DataFrame) -> pd.DataFrame:
    """补上字典里的 3 个派生列(店铺/国家/国家&sku); 源文件没有这几列。"""
    pairs = [split_store_country(value) for value in frame["文件名"]]
    frame["店铺"] = [store for store, _ in pairs]
    frame["国家"] = [country for _, country in pairs]
    frame["国家&sku"] = frame["国家"].astype(str) + KEY_SEP + frame["sku"].astype(str)
    return frame.reindex(columns=OUTPUT_COLS)


_SITE_RE = re.compile(r"fba_inventory\s+([A-Za-z]{2})\s+(\d{4}-\d{2}-\d{2})", re.IGNORECASE)


def parse_site(name: str) -> tuple[str, str] | None:
    """从 ``fba_inventory US 2026-12-08.xlsx`` 解析 ``(站点, 日期)``; 不合命名返回 None。"""
    match = _SITE_RE.search(name)
    if not match:
        return None
    return match.group(1).upper(), match.group(2)


def _keys(name: object) -> tuple[str, ...]:
    """列名比较键: 统一空白后按小写比较; 同时生成空格版与连字符版两种写法。"""
    text = str(name).replace("\u3000", " ").replace("\u00a0", " ")
    spaced = " ".join(text.split()).casefold()
    return spaced, spaced.replace(" ", "-")


def _build_lookup() -> dict[str, str]:
    lookup: dict[str, str] = {}
    for canonical in KNOWN_COLS:
        for key in _keys(canonical):
            lookup.setdefault(key, canonical)
    for canonical, aliases in ALIASES.items():
        for alias in aliases:
            for key in _keys(alias):
                lookup.setdefault(key, canonical)
    return lookup


_LOOKUP = _build_lookup()


def canonical_of(name: object) -> str | None:
    """原始列名 -> 统一字段; 认不出来返回 None。"""
    for key in _keys(name):
        canonical = _LOOKUP.get(key)
        if canonical is not None:
            return canonical
    return None


@dataclass
class Normalized:
    """一个文件归一后的结果与差异清单。"""

    source: Path
    site: str
    date: str
    frame: pd.DataFrame  # 已筛行、已裁到 OUTPUT_COLS
    raw_columns: list[str]
    mapping: dict[str, str]  # 统一字段 -> 该文件的原始列名(含未输出但认出来的列)
    unmapped: list[str] = field(default_factory=list)  # 认不出来的原始列
    duplicated: dict[str, list[str]] = field(default_factory=dict)  # 同一统一字段被多列命中
    rows_in: int = 0  # 筛选前行数
    rows_out: int = 0  # 筛选后行数

    @property
    def missing(self) -> list[str]:
        """该站点没有的输出列(输出里留空); 派生列不算。"""
        return [col for col in SOURCE_COLS if col not in self.mapping]


def normalize_frame(
    frame: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, str], list[str], dict[str, list[str]]]:
    """原表 -> ``OUTPUT_COLS`` 列的统一表(不筛行)。返回 ``(表, 映射, 未识别列, 重复命中)``。

    :raises ValueError: 缺 ``文件名`` / ``snapshot-date`` / ``sku`` 或 ``recommended-action``
    """
    mapping: dict[str, str] = {}
    unmapped: list[str] = []
    duplicated: dict[str, list[str]] = {}

    for raw in frame.columns:
        canonical = canonical_of(raw)
        if canonical is None:
            unmapped.append(str(raw))
            continue
        if canonical in mapping:
            duplicated.setdefault(canonical, [mapping[canonical]]).append(str(raw))
            continue
        mapping[canonical] = str(raw)

    missing_key = [col for col in (*KEY_COLS, FILTER_COL) if col not in mapping]
    if missing_key:
        raise ValueError(
            f"缺少关键列 {missing_key}(需要 {[*KEY_COLS, FILTER_COL]}), "
            f"实际列: {list(frame.columns)}"
        )

    chosen = [mapping[col] for col in SOURCE_COLS if col in mapping]
    out = frame.loc[:, chosen].rename(
        columns={raw: col for col, raw in mapping.items() if col in SOURCE_COLS}
    )
    out = out.reindex(columns=SOURCE_COLS)
    return add_derived(out), mapping, unmapped, duplicated


def keep_outlet_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """只保留 ``recommended-action = Create Outlet deal`` 的行(忽略大小写与首尾空白)。"""
    action = frame[FILTER_COL].astype("string").str.strip().str.casefold()
    return frame.loc[action == FILTER_VALUE.casefold()].reset_index(drop=True)


def normalize_file(path: Path, *, sheet: str | int = 0) -> Normalized:
    """读一个 ``fba_inventory*.xlsx``, 归一字段并筛出要做奥莱的行。"""
    frame = pd.read_excel(path, sheet_name=sheet, engine="calamine")
    frame.columns = [str(col) for col in frame.columns]
    parsed = parse_site(path.name)
    unified, mapping, unmapped, duplicated = normalize_frame(frame)
    rows_in = len(unified)
    unified = keep_outlet_rows(unified)
    if parsed is not None:
        site, date = parsed
    else:
        raw_site = mapping.get("marketplace")
        site = ""
        if raw_site and raw_site in frame.columns:
            site = str(frame[raw_site].dropna().iloc[0]) if not frame.empty else ""
        site = (site or path.stem).upper()[:31]
        date = ""
    return Normalized(
        source=path,
        site=site,
        date=date,
        frame=unified,
        raw_columns=[str(col) for col in frame.columns],
        mapping=mapping,
        unmapped=unmapped,
        duplicated=duplicated,
        rows_in=rows_in,
        rows_out=len(unified),
    )
