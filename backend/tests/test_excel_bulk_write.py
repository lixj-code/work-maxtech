"""utils.excel 大表写出(_write_bulk)的回归测试: 共享字符串 + 数字/空值 要能原样读回。"""

from __future__ import annotations

from io import BytesIO

import pandas as pd

from maxtech_backend.utils.excel import BULK_CELLS, ExcelTool


def _big_frame(rows: int = 3000, cols: int = 80) -> pd.DataFrame:
    """3000 x 80 = 24 万格, 超过大表阈值, 且含中文/空值/小数。"""
    assert rows * cols >= BULK_CELLS
    data: dict[str, list] = {}
    for col in range(cols):
        name = f"列{col}"
        if col % 3 == 0:
            data[name] = [f"文本{col}-{row}" if row % 7 else None for row in range(rows)]
        elif col % 3 == 1:
            data[name] = [None if row % 11 == 0 else row * 1.5 for row in range(rows)]
        else:
            data[name] = [row if row % 5 else None for row in range(rows)]
    return pd.DataFrame(data)


def test_bulk_write_roundtrip():
    frame = _big_frame()
    data = ExcelTool.write({"大表": frame})
    assert isinstance(data, bytes) and data

    back = pd.read_excel(BytesIO(data), sheet_name="大表", engine="calamine")
    assert list(back.columns) == list(frame.columns)
    assert back.shape == frame.shape

    for column in frame.columns:
        original, actual = frame[column], back[column]
        if pd.api.types.is_numeric_dtype(original):
            diff = (original.fillna(0).astype(float) - actual.fillna(0).astype(float)).abs()
            assert (diff < 1e-9).all(), f"数值列 {column} 有差异"
        else:
            same = original.fillna("").astype(str).values == actual.fillna("").astype(str).values
            assert same.all(), f"文本列 {column} 有差异"


def test_small_write_still_works():
    frame = pd.DataFrame({"文本": ["甲", "乙"], "数值": [1, 2.5]})
    back = pd.read_excel(
        BytesIO(ExcelTool.write({"小表": frame})), sheet_name="小表", engine="calamine"
    )
    assert list(back["文本"]) == ["甲", "乙"]
    assert list(back["数值"]) == [1, 2.5]
