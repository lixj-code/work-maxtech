"""库存表汇总: 站点分表、运营过滤、颜色/批注/数字格式逐格复制。"""

from __future__ import annotations

from pathlib import Path

import openpyxl
from conftest import stub_app
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

from maxtech_backend.execution import RunContext
from maxtech_backend.tools.inventory_summary.constants import output_name
from maxtech_backend.tools.inventory_summary.pipeline import run
from maxtech_backend.tools.inventory_summary.reader import read_table, site_from_filename

APP = stub_app("inventory_summary", ("read", "write"))

_COLUMNS = [
    "品类",
    "(Child)ASIN",
    "产品编码",
    "SKU",
    "MSKU",
    "fulfillable",
    "30d销量",
    "7d日均销量",
    "加权日均销量",
    "1d日销量",
    "运营",
]
_YELLOW = PatternFill("solid", start_color="FFFFFF00", end_color="FFFFFF00")
_BLUE = PatternFill("solid", start_color="FFDAF7FA", end_color="FFDAF7FA")


def _write_book(path: Path, *, alias: bool = False, rows: list[list] | None = None) -> None:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "库存监测"
    workbook.create_sheet("库存")

    header = list(_COLUMNS)
    if alias:  # JP 一套表头
        header[2] = "产品编号"
        header[5] = "T_fulfillable"
        header[9] = "1d销量"
    sheet.append(header)

    rows = rows or []
    for offset, row in enumerate(rows, start=2):
        sheet.append(row)
        sheet.cell(offset, 5).number_format = "General"
        sheet.cell(offset, 6).fill = _BLUE
        sheet.cell(offset, 7).number_format = "0_);[Red]\\(0\\)"
        if row[4] == "MSKU-NEW":
            sheet.cell(offset, 5).fill = _YELLOW
            sheet.cell(offset, 5).comment = Comment("3个月内新品", "运营")
    workbook.save(path)


def _row(msku: str, operator: str, sales: int = 100) -> list:
    return [
        "3C03-保护膜",
        f"B0{msku}",
        "Procase-X",
        "SKU-1",
        msku,
        10,
        sales,
        3.5,
        3.2,
        2,
        operator,
    ]


def test_site_from_filename() -> None:
    assert site_from_filename(Path("US1库存-12.7（汇总）.xlsx")) == "US"
    assert site_from_filename(Path("JP库存-12.1.xlsx")) == "JP"


def test_read_table_filters_and_keeps_styles(tmp_path) -> None:
    path = tmp_path / "MX库存-1.1.xlsx"
    _write_book(
        path,
        rows=[
            _row("MSKU-1", "唐雪", 300),
            _row("MSKU-2", "毛烨程", 200),
            _row("", "唐雪", 100),
            _row("MSKU-NEW", "唐雪", 50),
        ],
    )
    table = read_table(path)
    assert [row.values[4] for row in table.rows] == ["MSKU-1", "MSKU-NEW"]
    assert table.skipped_operator == 1
    assert table.skipped_empty == 1
    new_row = table.rows[1]
    assert new_row.styles[4].fill.fgColor.rgb == "FFFFFF00"
    assert new_row.styles[4].comment.text == "3个月内新品"
    assert new_row.styles[5].fill.fgColor.rgb == "FFDAF7FA"
    assert new_row.styles[6].number_format == "0_);[Red]\\(0\\)"


def test_fast_reader_matches_openpyxl(tmp_path) -> None:
    """流式 XML 解析与 openpyxl 慢路径逐格一致(颜色/格式/批注/过滤)。"""
    from maxtech_backend.tools.inventory_summary import reader as slow

    path = tmp_path / "AE库存-1.1.xlsx"
    _write_book(
        path,
        rows=[
            _row("MSKU-1", "唐雪", 10),
            _row("MSKU-NEW", "唐雪", 20),
            _row("MSKU-2", "毛烨程", 30),
        ],
    )
    fast = read_table(path)
    indexes, headers, _missing, kept, skipped_empty, skipped_operator = slow._read_values(
        path, sheet="库存监测", exclude_operators=slow.EXCLUDE_OPERATORS
    )
    _header_styles, body_styles = slow._read_styles(
        path, sheet="库存监测", indexes=indexes, row_numbers=[row[0] for row in kept]
    )

    assert list(fast.headers) == headers
    assert (fast.skipped_empty, fast.skipped_operator) == (skipped_empty, skipped_operator)
    assert [row.values for row in fast.rows] == [row[1] for row in kept]
    for mine, theirs in zip(fast.rows, body_styles, strict=True):
        for cell, expected in zip(mine.styles, theirs, strict=True):
            assert cell.number_format == expected.number_format
            assert (cell.comment.text if cell.comment else None) == (
                expected.comment.text if expected.comment else None
            )
            assert (cell.fill.fgColor.rgb if cell.fill and cell.fill.fill_type else None) == (
                expected.fill.fgColor.rgb if expected.fill and expected.fill.fill_type else None
            )


def test_run_writes_sheets_in_reference_order(tmp_path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    out.mkdir()
    _write_book(src / "MX库存-1.1.xlsx", rows=[_row("MSKU-MX", "唐雪")])
    _write_book(src / "US1库存-1.1.xlsx", rows=[_row("MSKU-NEW", "姜敏敏")])
    _write_book(src / "JP库存-1.1.xlsx", alias=True, rows=[_row("MSKU-JP", "魏盈川")])

    ctx = RunContext(
        run_id="test",
        app=APP,
        output_dir=out,
        inputs={"input_dir": str(src), "exclude_ops": "毛烨程,停售"},
        inputs_origin={},
        options={},
        emit=lambda event: None,
    )
    run(ctx)

    result = out / output_name()
    assert result.exists()
    workbook = openpyxl.load_workbook(result)
    assert workbook.sheetnames == ["合并", "US", "JP", "MX"]
    assert workbook["US"].auto_filter.ref == "A1:K2"
    merged = workbook["合并"]
    assert merged.auto_filter.ref == "A1:L4"
    assert [cell.value for cell in merged[1]] == [
        "站点",
        "ASIN",
        "品类",
        "产品编码",
        "SKU",
        "MSKU",
        "fulfillable",
        "30d销量",
        "7d日均销量",
        "加权日均销量",
        "1d日销量",
        "运营",
    ]
    assert [merged.cell(row, 1).value for row in range(2, 5)] == ["US", "JP", "MX"]
    assert merged.cell(2, 6).fill.fgColor.rgb == "FFFFFF00"  # 合并表也带颜色
    assert merged.cell(2, 6).comment.text == "3个月内新品"
    assert [cell.value for cell in workbook["US"][1]] == [
        "(Child)ASIN",
        "品类",
        "产品编码",
        "SKU",
        "MSKU",
        "fulfillable",
        "30d销量",
        "7d日均销量",
        "加权日均销量",
        "1d日销量",
        "运营",
    ]
    assert workbook["US"].cell(2, 5).value == "MSKU-NEW"
    assert workbook["US"].cell(2, 5).fill.fgColor.rgb == "FFFFFF00"  # 颜色带过来了
    assert workbook["US"].cell(2, 5).comment.text == "3个月内新品"
    assert workbook["US"].cell(1, 1).font.b is True
    assert workbook["JP"][1][2].value == "产品编号"  # 表头取源表原文
    workbook.close()
