"""读取站点库存表的「库存监测」sheet: 值 + 填充色 + 数字格式 + 批注。

openpyxl 一次加载只能二选一:
- ``data_only=True`` 拿到公式的缓存值, 但拿不到样式;
- ``data_only=False`` 拿到样式与批注, 但公式列给的是公式串。

所以分两遍读: 第一遍流式只取值(内存小), 第二遍整本加载只取保留行的样式。
这正是「保留颜色」的关键 —— 每个输出单元格的填充色与数字格式都逐格复制源单元格。
"""

from __future__ import annotations

import re
from copy import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openpyxl

from maxtech_backend.tools.inventory_summary.constants import (
    COLUMN_WIDTH,
    COLUMNS,
    EXCLUDE_OPERATORS,
    HEADER_ROW,
    SHEET_NAME,
    norm_header,
)
from maxtech_backend.utils.log import warn


class SourceTableError(ValueError):
    """源表缺 sheet / 缺关键列等无法继续的情况。"""


@dataclass
class CellStyle:
    """一个单元格要复制的样式信息。"""

    fill: Any = None
    number_format: str = "General"
    comment: Any = None


@dataclass
class RowData:
    index: int  # Excel 行号(1 起), 第二遍按它取样式
    values: tuple[Any, ...]
    styles: tuple[CellStyle, ...] = ()


@dataclass
class Table:
    """一个站点文件的读取结果。"""

    site: str
    source: Path
    headers: tuple[str, ...]
    header_styles: tuple[CellStyle, ...]
    rows: list[RowData] = field(default_factory=list)
    skipped_empty: int = 0
    skipped_operator: int = 0
    missing_fields: tuple[str, ...] = ()

    @property
    def row_count(self) -> int:
        return len(self.rows)


def site_from_filename(path: Path) -> str:
    """站点代号: ``US1库存-12.7（汇总）.xlsx`` → ``US``。"""
    stem = Path(path).stem
    match = re.match(r"([A-Za-z]+)", stem)
    if match:
        return match.group(1).upper()
    head = stem.split("库存")[0]
    return head.upper() or stem[:2].upper()


def _locate_columns(header_row: tuple[Any, ...]) -> tuple[dict[str, int], list[str], list[str]]:
    """按别名定位列; 返回 (字段→列下标, 输出表头文字, 缺的字段)。"""
    lookup: dict[str, int] = {}
    for index, value in enumerate(header_row):
        key = norm_header(value)
        if key and key not in lookup:
            lookup[key] = index

    column_index: dict[str, int] = {}
    headers: list[str] = []
    missing: list[str] = []
    for column in COLUMNS:
        hit = next(
            (
                lookup[alias]
                for alias in (norm_header(a) for a in column.aliases)
                if alias in lookup
            ),
            None,
        )
        if hit is None:
            headers.append(column.aliases[0])
            missing.append(column.field)
            continue
        column_index[column.field] = hit
        raw = str(header_row[hit] or "").strip()
        headers.append(raw or column.aliases[0])
    if "msku" in missing or "operator" in missing:
        raise SourceTableError(f"「{SHEET_NAME}」缺少关键列: {', '.join(missing)}")
    return column_index, headers, missing


def _read_values(
    path: Path,
    *,
    sheet: str,
    exclude_operators: tuple[str, ...],
) -> tuple[dict[str, int], list[str], list[str], list[tuple[int, tuple[Any, ...]]], int, int]:
    """第一遍: 流式读值, 只留下过滤后的行(行号 + 11 个字段的值)。"""
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        if sheet not in workbook.sheetnames:
            raise SourceTableError(f"{Path(path).name} 没有「{sheet}」sheet")
        worksheet = workbook[sheet]
        rows = worksheet.iter_rows(values_only=True)
        try:
            header_row = next(rows)
        except StopIteration as exc:
            raise SourceTableError(f"{Path(path).name} 的「{sheet}」是空表") from exc
        column_index = _locate_columns(tuple(header_row))
        indexes, headers, missing = column_index

        kept: list[tuple[int, tuple[Any, ...]]] = []
        skipped_empty = 0
        skipped_operator = 0
        for offset, row in enumerate(rows, start=HEADER_ROW + 1):
            values = tuple(row[index] if index < len(row) else None for index in indexes.values())
            if all(value is None or str(value).strip() == "" for value in values):
                skipped_empty += 1
                continue
            msku = str(row[indexes["msku"]] or "").strip() if "msku" in indexes else ""
            if not msku:
                skipped_empty += 1
                continue
            operator = str(row[indexes["operator"]] or "").strip() if "operator" in indexes else ""
            if operator in exclude_operators:
                skipped_operator += 1
                continue
            kept.append((offset, values))
        return indexes, headers, missing, kept, skipped_empty, skipped_operator
    finally:
        workbook.close()


def _read_styles(
    path: Path,
    *,
    sheet: str,
    indexes: dict[str, int],
    row_numbers: list[int],
) -> tuple[list[CellStyle], list[CellStyle]]:
    """第二遍: 只取表头与保留下来的行, 逐格抄填充色/数字格式/批注。"""
    workbook = openpyxl.load_workbook(path)
    try:
        worksheet = workbook[sheet]
        ordered_indexes = list(indexes.values())

        header_styles: list[CellStyle] = []
        for index in ordered_indexes:
            cell = worksheet.cell(row=HEADER_ROW, column=index + 1)
            header_styles.append(
                CellStyle(
                    fill=copy(cell.fill),
                    number_format=cell.number_format,
                    comment=copy(cell.comment) if cell.comment else None,
                )
            )

        body_styles: list[list[CellStyle]] = []
        for row_number in row_numbers:
            styles: list[CellStyle] = []
            for index in ordered_indexes:
                cell = worksheet.cell(row=row_number, column=index + 1)
                styles.append(
                    CellStyle(
                        fill=copy(cell.fill),
                        number_format=cell.number_format,
                        comment=copy(cell.comment) if cell.comment else None,
                    )
                )
            body_styles.append(styles)
        return header_styles, body_styles
    finally:
        workbook.close()


def read_table(
    path: str | Path,
    *,
    sheet: str = SHEET_NAME,
    exclude_operators: tuple[str, ...] = EXCLUDE_OPERATORS,
    with_styles: bool = True,
) -> Table:
    """读一个站点文件。``with_styles=False`` 只取值, 给对比/测试用。

    ``.xlsx`` 走 :mod:`tools.inventory_summary.xlsx_reader` 的流式 XML 解析,
    比 openpyxl 整本加载快一个数量级(30 MB 站点表 40 秒 → 2~5 秒);
    解析失败(非标准 xlsx / 线程批注等)时回落 openpyxl, 结果不变。
    """
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        try:
            from maxtech_backend.tools.inventory_summary.xlsx_reader import read_xlsx_table

            return read_xlsx_table(
                path, sheet=sheet, exclude_operators=exclude_operators, with_styles=with_styles
            )
        except Exception as exc:  # noqa: BLE001 - 非标准 xlsx 回落慢路径, 仍要能出结果
            warn(f"{path.name}: 快速解析失败({exc}), 改用 openpyxl")

    indexes, headers, missing, kept, skipped_empty, skipped_operator = _read_values(
        path, sheet=sheet, exclude_operators=exclude_operators
    )
    table = Table(
        site=site_from_filename(path),
        source=path,
        headers=tuple(headers),
        header_styles=(),
        rows=[RowData(index=row_number, values=values) for row_number, values in kept],
        skipped_empty=skipped_empty,
        skipped_operator=skipped_operator,
        missing_fields=tuple(missing),
    )
    if with_styles and table.rows:
        header_styles, body_styles = _read_styles(
            path, sheet=sheet, indexes=indexes, row_numbers=[row.index for row in table.rows]
        )
        table.header_styles = tuple(header_styles)
        for row, styles in zip(table.rows, body_styles, strict=True):
            row.styles = tuple(styles)
    return table


def column_width() -> float:
    """统一列宽(与参考产物接近)。"""
    return COLUMN_WIDTH
