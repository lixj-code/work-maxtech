"""各来源共用的读取与归一工具。

一类源表 = 一个 `Source` 声明 + 可选的 prepare 函数;结构差异(多 sheet/多文件/
中文站点映射/MSKU 多值拆分)全部由各来源自己的 prepare 承担。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from maxtech_backend.tools.relation_table.constants import (
    DATA_COLS,
    MSKU_SEP_PATTERN,
    SITE_CODE,
    TARGET_COLS,
)
from maxtech_backend.utils import log
from maxtech_backend.utils.excel import ExcelTool


@dataclass(frozen=True)
class Source:
    """一类源表的读取约定。"""

    name: str
    channel: str  # 所属渠道: 领星
    patterns: tuple[str, ...]  # 文件名模式;latest=True 时只用第一个
    mapping: dict[str, str | None]  # 目标列 -> 源列名(None=留空)
    latest: bool = False  # True: 只取最新一个文件;False: 取全部匹配文件
    all_sheets: bool = False  # True: 工作簿全部 sheet 上下拼接
    sheet: str | None = None  # 指定 sheet;None 表示第一个
    header: int = 0  # 表头行下标
    prepare: Callable[[pd.DataFrame], pd.DataFrame] | None = None  # 逐文件结构归一


def read(source: Source, path: Path) -> pd.DataFrame:
    """读一个源文件并做结构归一。"""
    with ExcelTool(path) as book:
        if source.all_sheets:
            frame = book.read_concat()
        else:
            frame = book.read_sheet(source.sheet or book.sheet_names()[0], header=source.header)
    return source.prepare(frame) if source.prepare else frame


def to_target(frame: pd.DataFrame, source: Source, file_label: str) -> pd.DataFrame:
    """按映射取列并补空,输出统一结构;映射列缺失直接报错,不静默丢列。

    分组=业务口径(内部列,输出时即 sheet 名),来源=实际文件名(精细追溯)。
    """
    missing = [src for src in source.mapping.values() if src and src not in frame.columns]
    if missing:
        raise ValueError(f"[{source.name}] 缺少列:{missing},实际包含 {list(frame.columns)}")

    out = pd.DataFrame({"分组": source.name, "来源": file_label}, index=frame.index)
    for target in DATA_COLS:
        src = source.mapping.get(target)
        # 空值统一为空串(源 NaN 也归一),否则「空串 vs NaN」会被当成两行,Excel 回读后又变成同一行
        out[target] = frame[src].fillna("") if src else ""
    return out[TARGET_COLS]


def map_site(frame: pd.DataFrame, col: str = "国家") -> pd.DataFrame:
    """中文站点名映射为代码(美国→US);未识别置空并打印警告,便于发现新增站点。"""
    _require(frame, col)
    raw = frame[col].fillna("").astype(str).str.strip()
    mapped = raw.map(SITE_CODE)
    unknown = mapped.isna() & raw.ne("")
    if unknown.any():
        counts = raw[unknown].value_counts()
        detail = "、".join(f"「{name}」{count} 行" for name, count in counts.items())
        log.warn(f"[警告] 未识别的站点名已置空: {detail}(请在 SITE_CODE 补充)")
    return frame.assign(**{col: mapped.fillna("")})


def explode_msku(frame: pd.DataFrame, col: str = "MSKU") -> pd.DataFrame:
    """把多值列按分隔符拆成一行一值;MSKU 内部可含空格,所以不按空格拆。"""
    _require(frame, col)
    values = frame[col].fillna("").astype(str).str.split(MSKU_SEP_PATTERN)
    frame = frame.assign(**{col: values}).explode(col, ignore_index=True)
    return frame.assign(**{col: frame[col].astype(str).str.strip()})


def explode_msku_sku(
    frame: pd.DataFrame, msku_col: str = "MSKU", sku_col: str = "SKU"
) -> pd.DataFrame:
    """MSKU/SKU 多值按位置配对拆成多行(源表一行对应多 MSKU、多 SKU 时使用)。

    等长 → 逐位配对(第 i 个 MSKU ↔ 第 i 个 SKU,导出顺序即对应关系);
    不等长 → 笛卡尔积兜底,不丢组合(后续渠道去重收敛);
    单值/空值行自然兼容,结果不变。
    """
    _require(frame, msku_col)
    _require(frame, sku_col)
    frame = frame.copy()  # 上游 prepare 已多次 assign,先复制消除碎片化警告
    ms = frame[msku_col].fillna("").astype(str).str.split(MSKU_SEP_PATTERN)
    sk = frame[sku_col].fillna("").astype(str).str.split(MSKU_SEP_PATTERN)

    def _pair(m: list[str], s: list[str]) -> list[tuple[str, str]]:
        m = [v.strip() for v in m if v.strip()] or [""]
        s = [v.strip() for v in s if v.strip()] or [""]
        return list(zip(m, s, strict=True)) if len(m) == len(s) else [(a, b) for a in m for b in s]

    frame = frame.assign(**{"_pair": [_pair(m, s) for m, s in zip(ms, sk, strict=True)]})
    frame = frame.explode("_pair", ignore_index=True)
    pairs = frame["_pair"].astype(object)
    out = frame.assign(**{msku_col: pairs.str[0], sku_col: pairs.str[1]})
    return out.drop(columns="_pair").copy()  # copy 消除多次 assign 造成的碎片化警告


def _require(frame: pd.DataFrame, col: str) -> None:
    """校验列存在,缺失时报出实际列名。"""
    if col not in frame.columns:
        raise ValueError(f"缺少列:{col},实际包含 {list(frame.columns)}")
