"""销量对比的数据契约: 规定清洗后明细"长什么样"(即例子里 schemas.py 的 UserRow)。

SalesRow 是 adapter 层与 processor 层之间的唯一约定:
不管数据来自 Excel 还是将来的 API, adapter 都负责把它变成 ``list[SalesRow]``;
processor 只认 SalesRow, 不关心数据来源。
KEEP_COLS 从模型字段派生, 契约与清洗层取列永远一致, 不会两处维护漂移。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, field_validator


class SalesRow(BaseModel):
    """清洗后进入对比层的单行明细(字段名与原 core.py 的 KEEP_COLS 完全一致)。"""

    model_config = ConfigDict(coerce_numbers_to_str=True)  # SPU 等被 Excel 读成数字时自动转文本

    日期: str  # 归一化后的周期区间, 如 "2026-09-30~2026-10-06"
    国家: str
    SPU: str
    销量: float
    销售额: float
    广告花费: float
    销售净毛利: float
    小类排名: int | Literal["-"] | None = None  # "-" 是原表的空缺占位,对比层统一按 0 处理
    销售负责人: str
    品类: str | None = None  # 关系表匹配链未回填到产品类目时为空
    组别: str | None = None  # 运营无组别时为空, 对比层按"其他"处理

    @field_validator("日期", mode="before")
    @classmethod
    def _date_like_to_str(cls, value: object) -> object:
        """Excel 读出的日期可能是 Timestamp 等非字符串, 与原流程 str() 行为保持一致。"""
        if isinstance(value, str) or value is None:
            return value
        if isinstance(value, datetime | date):
            return str(value)
        return value


KEEP_COLS: list[str] = list(SalesRow.model_fields)  # 清洗后进入对比层的固定字段(列序即模型字段序)

# 文本列里的 NaN 语义是"没有值", 转 None 交给 Optional 字段, 避免变成字符串 "nan"
_TEXT_NULLABLE = ("小类排名", "品类", "组别")


def rows_from_frame(df: pd.DataFrame) -> list[SalesRow]:
    """把清洗后的明细 DataFrame 逐行校验成模型列表(在此暴露不合契约的脏数据)。"""
    records = df.to_dict("records")
    for record in records:
        for field in _TEXT_NULLABLE:
            if pd.isna(record.get(field)):
                record[field] = None
    return [SalesRow.model_validate(record) for record in records]


def frame_from_rows(rows: list[SalesRow]) -> pd.DataFrame:
    """把模型列表转回 DataFrame(列序 = KEEP_COLS; None 回落为 NaN, 与原清洗输出一致)。"""
    return pd.DataFrame([row.model_dump() for row in rows], columns=KEEP_COLS)
