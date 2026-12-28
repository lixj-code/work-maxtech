"""奥特莱推荐-拆表: 分组命名 / 只留结果列 / 不带公式 / 保留颜色 的单测。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from conftest import stub_app
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from maxtech_backend.execution import RunContext
from maxtech_backend.tools.outlet_split import pipeline
from maxtech_backend.tools.outlet_split.constants import GROUP_HEADER, SHEET_NAME
from maxtech_backend.tools.outlet_split.pipeline import locate_result, preflight
from maxtech_backend.tools.outlet_split.split import (
    file_date,
    is_candidate,
    output_name,
    parse_date,
    read_sheet1,
    split_group_key,
)

APP = stub_app("outlet_split", ("scan", "split"))

SRC_NAME = "奥特莱推荐--2026.12.08.xlsx"


# ------------------------------------------------------------------ 命名口径
def test_output_name_matches_user_example() -> None:
    """用户给的样子: 奥特莱推荐-US-2026.12.08 - 昆明.xlsx。"""
    assert output_name("US-昆明", "2026.12.08") == "奥特莱推荐-US-2026.12.08 - 昆明.xlsx"
    assert output_name("US-深圳", "2026.12.08") == "奥特莱推荐-US-2026.12.08 - 深圳.xlsx"


def test_output_name_without_country() -> None:
    assert output_name("昆明", "2026.12.08") == "奥特莱推荐-2026.12.08 - 昆明.xlsx"


def test_split_group_key() -> None:
    assert split_group_key("US-昆明") == ("US", "昆明")
    assert split_group_key(" AU-义乌 ") == ("AU", "义乌")
    assert split_group_key("昆明") == ("", "昆明")


def test_parse_date_variants() -> None:
    assert parse_date("奥特莱推荐--2026.12.08") == "2026.12.08"
    assert parse_date("奥特莱推荐-US-2026.12.8 - 副本") == "2026.12.08"
    assert parse_date("奥特莱推荐-2026年12月08日") == "2026.12.08"
    assert parse_date("奥特莱推荐-结果表") is None


def test_is_candidate_skips_upstream_and_outputs() -> None:
    assert not is_candidate(Path("奥特莱推荐-fba_inventory-统一字段.xlsx"))
    assert not is_candidate(Path("奥特莱推荐-US-2026.12.08 - 昆明.xlsx"))
    assert not is_candidate(Path("奥特莱推荐--2026.12.08.csv"))
    assert is_candidate(Path("奥特莱推荐--2026.12.08.xlsx"))


# ------------------------------------------------------------------ 造一个结果表
def _make_source(path: Path, *, blank_group_row: bool = True) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET_NAME
    header = ["配送费", "判断", "备注", "数量", "金额", GROUP_HEADER]
    for column, name in enumerate(header, start=1):
        sheet.cell(row=1, column=column, value=name)
    rows = [
        [1.5, "做奥莱-奥莱盈利", "a", 2, 3.25, "US-昆明"],
        [2.5, "不做奥莱", "b", 4, 7.5, "US-昆明"],
        [3.5, "做奥莱-仓储费高", "c", 6, 9.75, "US-深圳"],
    ]
    if blank_group_row:
        rows.append([4.5, "降价", "d", 8, 12.5, None])
    for row_index, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            sheet.cell(row=row_index, column=column, value=value)
    # 颜色 + 数字格式 + 列宽 + 冻结: 都要能在产物里看到
    sheet["B2"].fill = PatternFill(start_color="FFFFFF00", end_color="FFFFFF00", fill_type="solid")
    sheet["B2"].font = Font(bold=True)
    sheet["E2"].number_format = "0.00%"
    sheet.column_dimensions["A"].width = 12.5
    sheet.freeze_panes = "E2"
    other = book.create_sheet("关系表")
    other["A1"] = "不该出现在产物里"
    book.save(path)


@pytest.fixture()
def source_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "奥特莱推荐"
    folder.mkdir()
    _make_source(folder / SRC_NAME)
    return folder


# ------------------------------------------------------------------ 读表
def test_read_sheet1_finds_group_column(tmp_path: Path) -> None:
    path = tmp_path / SRC_NAME
    _make_source(path)
    sheet = read_sheet1(path)
    assert sheet.group_index == 6  # 按表头「分组」找, 不是写死 AG
    assert sheet.output_cols == 5
    assert len(sheet.header) == 5
    assert set(sheet.groups) == {"US-昆明", "US-深圳"}
    assert len(sheet.groups["US-昆明"]) == 2
    assert sheet.blank_group_rows == 1
    assert sheet.rows_total == 4
    assert sheet.layout.freeze == "E2"
    assert sheet.layout.widths[1][0] == pytest.approx(12.5)


def test_read_sheet1_without_groups_raises(tmp_path: Path) -> None:
    path = tmp_path / SRC_NAME
    _make_source(path, blank_group_row=True)
    book = openpyxl.load_workbook(path)
    ws = book[SHEET_NAME]
    for row in range(2, ws.max_row + 1):
        ws.cell(row=row, column=6).value = None
    book.save(path)
    with pytest.raises(ValueError, match="没有值"):
        read_sheet1(path)


def test_read_sheet1_missing_sheet_raises(tmp_path: Path) -> None:
    book = Workbook()
    book.active.title = "别的表"
    path = tmp_path / SRC_NAME
    book.save(path)
    with pytest.raises(ValueError, match="没有工作表"):
        read_sheet1(path)


# ------------------------------------------------------------------ 整条流程
def test_run_splits_and_keeps_values_and_colors(source_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    ctx = RunContext(
        run_id="test",
        app=APP,
        output_dir=out,
        inputs={"input_dir": str(source_dir)},
        inputs_origin={},
        options={},
        emit=lambda event: None,
    )
    pipeline.run(ctx)

    names = sorted(path.name for path in out.iterdir() if path.suffix == ".xlsx")
    assert names == ["奥特莱推荐-US-2026.12.08 - 昆明.xlsx", "奥特莱推荐-US-2026.12.08 - 深圳.xlsx"]
    assert ctx._summary["分组数"] == 2
    assert ctx._summary["拆出文件数"] == 2
    assert ctx._summary["结果行数"] == 4
    assert ctx._summary["未分组行数"] == 1
    assert any("为空" in warning for warning in ctx._warnings)

    book = openpyxl.load_workbook(out / "奥特莱推荐-US-2026.12.08 - 昆明.xlsx")
    assert book.sheetnames == [SHEET_NAME]  # 其它工作表不带出来
    sheet = book[SHEET_NAME]
    assert sheet.max_row == 3 and sheet.max_column == 5  # 表头 + 2 行, 分组列不在产物里
    assert [sheet.cell(1, column).value for column in range(1, 6)] == [
        "配送费",
        "判断",
        "备注",
        "数量",
        "金额",
    ]
    assert sheet.cell(2, 4).value == 2 and sheet.cell(2, 5).value == 3.25

    formulas = [
        cell.coordinate for row in sheet.iter_rows() for cell in row if cell.data_type == "f"
    ]
    assert formulas == []

    assert sheet["B2"].fill.start_color.rgb == "FFFFFF00"
    assert sheet["B2"].font.b is True
    assert sheet["E2"].number_format == "0.00%"
    assert sheet.column_dimensions["A"].width == pytest.approx(12.5)
    assert sheet.freeze_panes == "E2"

    shenzhen = openpyxl.load_workbook(out / "奥特莱推荐-US-2026.12.08 - 深圳.xlsx")[SHEET_NAME]
    assert shenzhen.max_row == 2
    assert shenzhen.cell(2, 2).value == "做奥莱-仓储费高"


def test_locate_requires_input_folder(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="文件夹不存在"):
        locate_result({})
    with pytest.raises(ValueError, match="文件夹不存在"):
        locate_result({"input_dir": str(tmp_path / "没有这个目录")})


def test_run_uses_latest_when_folder_has_several(tmp_path: Path, source_dir: Path) -> None:
    older = source_dir / "奥特莱推荐--2026.12.01.xlsx"
    _make_source(older)
    chosen, others = locate_result({"input_dir": str(source_dir)})
    assert chosen.name == SRC_NAME
    assert [path.name for path in others] == [older.name]


# ------------------------------------------------------------------ 预检
def test_preflight_reports_source(source_dir: Path) -> None:
    report = preflight({"input_dir": str(source_dir)})
    assert report["ok"] is True
    assert report["estimate"]["file_count"] == 1
    assert report["checks"][0]["matched_files"][0]["name"] == SRC_NAME
    assert any("缓存值" in warning for warning in report["warnings"])


def test_preflight_reports_missing_folder(tmp_path: Path) -> None:
    report = preflight({"input_dir": str(tmp_path / "没有这个目录")})
    assert report["ok"] is False
    assert report["checks"][0]["level"] == "error"


def test_file_date_falls_back_to_mtime(tmp_path: Path) -> None:
    """文件名没日期时用修改时间, 保证拆出的文件名照样有日期。"""
    path = tmp_path / "奥特莱推荐-结果表.xlsx"
    _make_source(path)
    expected = datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y.%m.%d")
    assert file_date(path) == expected
