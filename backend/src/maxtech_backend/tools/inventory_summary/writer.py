"""把读到的站点表写成一份 xlsx: 表头 + 值 + 填充色 + 数字格式 + 批注。

样式逐格从 :class:`tools.inventory_summary.reader.CellStyle` 复制,
所以源表的黄/红标记、浅蓝底色与批注都会原样出现在产物里。
"""

from __future__ import annotations

from collections.abc import Iterable
from copy import copy
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from maxtech_backend.tools.inventory_summary.constants import (
    COLUMN_WIDTH,
    COLUMNS,
    FIELD_LABELS,
    MERGED_SHEET_NAME,
)
from maxtech_backend.tools.inventory_summary.reader import CellStyle, Table

_HEADER_FONT = Font(bold=True, size=11)
_HEADER_ALIGN = Alignment(horizontal="center", vertical="center")
_MERGED_HEADERS = ("站点",) + tuple(FIELD_LABELS[column.field] for column in COLUMNS)
_MSKU_FIELD_INDEX = next(index for index, column in enumerate(COLUMNS) if column.field == "msku")


def _apply_style(cell, style: CellStyle | None, *, header: bool = False) -> None:
    """只写「非默认」样式: General 数字格式与无填充不落样式, 大幅减少样式赋值。"""
    if style is not None:
        if style.fill is not None:
            # 样式对象只读复用, 不逐格 copy(逐格复制 PatternFill 会吃掉几秒)
            cell.fill = style.fill
        number_format = style.number_format or "General"
        if number_format != "General":
            cell.number_format = number_format
        if style.comment is not None:
            cell.comment = Comment(
                text=style.comment.text,
                author=style.comment.author or "库存表汇总",
                height=style.comment.height,
                width=style.comment.width,
            )
    if header:
        cell.font = copy(_HEADER_FONT)
        cell.alignment = copy(_HEADER_ALIGN)


class ReportWriter:
    """按站点分 sheet 累加写入; 另起一张「合并」sheet 放全部站点。"""

    def __init__(self, sites: Iterable[str], *, merged: bool = True) -> None:
        self.workbook = Workbook()
        self.workbook.remove(self.workbook.active)
        self._sheets: dict[str, Worksheet] = {}
        self._header_written: dict[str, bool] = {}
        self._rows: dict[str, int] = {}
        self._merged: Worksheet | None = None
        self._merged_rows = 0
        self._merged_header_comment = False
        if merged:
            merged_sheet = self.workbook.create_sheet(title=MERGED_SHEET_NAME, index=0)
            for column, header in enumerate(_MERGED_HEADERS, start=1):
                cell = merged_sheet.cell(row=1, column=column, value=header)
                _apply_style(cell, None, header=True)
                merged_sheet.column_dimensions[get_column_letter(column)].width = (
                    10 if column == 1 else COLUMN_WIDTH
                )
            self._merged = merged_sheet
        for site in sites:
            self._sheets[site] = self.workbook.create_sheet(title=site)
            self._header_written[site] = False
            self._rows[site] = 0

    def append(self, table: Table) -> int:
        """把一个文件的行追加到对应站点 sheet, 返回写入行数。"""
        site = table.site
        if site not in self._sheets:
            self._sheets[site] = self.workbook.create_sheet(title=site)
            self._header_written[site] = False
            self._rows[site] = 0
        sheet = self._sheets[site]

        if not self._header_written[site]:
            for column, (header, style) in enumerate(
                zip(table.headers, table.header_styles or (None,) * len(COLUMNS), strict=False),
                start=1,
            ):
                cell = sheet.cell(row=1, column=column, value=header)
                _apply_style(cell, style, header=True)
                sheet.column_dimensions[get_column_letter(column)].width = COLUMN_WIDTH
            self._header_written[site] = True

        start = self._rows[site] + 2
        for offset, row in enumerate(table.rows):
            row_number = start + offset
            for column, value in enumerate(row.values, start=1):
                cell = sheet.cell(row=row_number, column=column, value=value)
                style = row.styles[column - 1] if row.styles else None
                _apply_style(cell, style)
        self._rows[site] += len(table.rows)

        if self._merged is not None and table.rows:
            if not self._merged_header_comment:
                self._merged_header_comment = True
                comment = (
                    table.header_styles[_MSKU_FIELD_INDEX].comment if table.header_styles else None
                )
                if comment is not None:
                    self._merged.cell(1, _MSKU_FIELD_INDEX + 2).comment = Comment(
                        text=comment.text,
                        author=comment.author or "库存表汇总",
                        height=comment.height,
                        width=comment.width,
                    )
            start = self._merged_rows + 2
            for offset, row in enumerate(table.rows):
                row_number = start + offset
                site_cell = self._merged.cell(row=row_number, column=1, value=site)
                _apply_style(site_cell, None)
                for column, value in enumerate(row.values, start=2):
                    cell = self._merged.cell(row=row_number, column=column, value=value)
                    style = row.styles[column - 2] if row.styles else None
                    _apply_style(cell, style)
            self._merged_rows += len(table.rows)
        return len(table.rows)

    def finalize(self) -> None:
        """自动筛选与列宽收尾(空站点不保留)。"""
        for site, sheet in list(self._sheets.items()):
            rows = self._rows[site]
            if not rows:
                self.workbook.remove(sheet)
                del self._sheets[site]
                continue
            sheet.auto_filter.ref = f"A1:{get_column_letter(len(COLUMNS))}{rows + 1}"

        if self._merged is not None:
            if not self._merged_rows:
                self.workbook.remove(self._merged)
                self._merged = None
            else:
                self._merged.auto_filter.ref = (
                    f"A1:{get_column_letter(len(_MERGED_HEADERS))}{self._merged_rows + 1}"
                )

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.workbook.save(path)
        return path

    @property
    def row_counts(self) -> dict[str, int]:
        return {site: rows for site, rows in self._rows.items() if rows}

    @property
    def merged_row_count(self) -> int:
        return self._merged_rows
