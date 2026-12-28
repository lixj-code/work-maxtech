"""奥特莱推荐: 结果表口径(20 列/只留 Create Outlet deal/字典同序)单测。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from conftest import stub_app

from maxtech_backend.execution import RunContext
from maxtech_backend.tools.outlet_recommendation.constants import (
    DERIVED_COLS,
    DICT_SHEET,
    FIELD_ROWS,
    FILTER_VALUE,
    OUTPUT_COLS,
    OUTPUT_NAME,
    SOURCE_COLS,
)
from maxtech_backend.tools.outlet_recommendation.normalize import (
    keep_outlet_rows,
    normalize_file,
    normalize_frame,
    parse_site,
    split_store_country,
)
from maxtech_backend.tools.outlet_recommendation.pipeline import run

APP = stub_app("outlet_recommendation", ("normalize",))


# ------------------------------------------------------------------ 字段定义
def test_output_cols_shape() -> None:
    """列序照字段字典: 前 3 列是派生列, 之后 文件名 / snapshot-date / sku
    (结果表 $AF/$AH 靠它对齐)。"""
    assert OUTPUT_COLS[:3] == list(DERIVED_COLS)
    assert OUTPUT_COLS[3:6] == ["文件名", "snapshot-date", "sku"]
    assert len(OUTPUT_COLS) == 20
    assert "recommended-action" in OUTPUT_COLS


def test_field_rows_follow_user_dictionary() -> None:
    """字典 20 行、顺序照用户改定的表; 前 3 行是派生列, 其余 17 行对应源字段。"""
    assert len(FIELD_ROWS) == 20
    assert [result for result, *_ in FIELD_ROWS[:3]] == ["国家&sku", "店铺", "国家"]
    assert all(derived for _, _, _, derived in FIELD_ROWS[:3])
    sourced = [canonical for _, canonical, _, derived in FIELD_ROWS if not derived]
    assert sourced == SOURCE_COLS
    assert [c for result, c, _, _ in FIELD_ROWS if result == "270+"] == [
        "inv-age-271-to-365-days",
        "inv-age-366-to-455-days",
        "inv-age-456-plus-days",
        "inv-age-365-plus-days",
    ]


def test_dictionary_keeps_user_order() -> None:
    """字典行序 = 用户清单: 基础列在前, 270+ 之后是 recommended-action、仓储费、价格、供应天数。"""
    results = [canonical for _, canonical, _, _ in FIELD_ROWS]
    assert results.index("recommended-action") > results.index("inv-age-365-plus-days")
    assert results.index("estimated-storage-cost-next-month") > results.index("recommended-action")
    assert results[-2:] == [
        "Short term historical days of supply",
        "Long term historical days of supply",
    ]


def test_parse_site() -> None:
    assert parse_site("fba_inventory US 2026-12-08.xlsx") == ("US", "2026-12-08")
    assert parse_site("fba_inventory AU 2026-12-08 - 副本.xlsx") == ("AU", "2026-12-08")
    assert parse_site("库存状况报告汇总.xlsx") is None


def test_split_store_country_matches_result_sheet_formula() -> None:
    """店铺=文件名第一个 _ 之前去掉末 3 位区域后缀; 国家=店铺末 2 位(与 $AF 的 MID/RIGHT 一致)。"""
    assert split_store_country("AVO-US-NA_库存状况报告_FBA.txt") == ("AVO-US", "US")
    assert split_store_country("LOL-AU-AU_x.txt") == ("LOL-AU", "AU")
    assert split_store_country("CB-ES-EU_y.txt") == ("CB-ES", "ES")
    assert split_store_country("T-JP-JP_z.txt") == ("T-JP", "JP")


# ------------------------------------------------------------------ 列归一与筛行
def _frame(**columns: list[object]) -> pd.DataFrame:
    return pd.DataFrame(columns)


def _base(action: list[str]) -> dict[str, list[object]]:
    return {
        "文件名": ["AME-US-NA_x.txt"] * len(action),
        "snapshot-date": ["2026-12-07"] * len(action),
        "sku": [f"SKU-{index}" for index in range(len(action))],
        "recommended-action": action,
    }


def test_alias_and_trim_columns() -> None:
    frame = _frame(
        **{
            **_base([FILTER_VALUE]),
            "inv-age-356-plus-days": [7],  # 用户清单里的 356 写法
            "Your  price": [9.99],  # 旧导出的空格写法
            "product-name": ["不该输出的一列"],
        }
    )
    unified, mapping, unmapped, duplicated = normalize_frame(frame)

    assert unified.loc[0, "inv-age-365-plus-days"] == 7
    assert unified.loc[0, "your-price"] == 9.99
    assert unified.loc[0, "店铺"] == "AME-US"
    assert unified.loc[0, "国家"] == "US"
    assert unified.loc[0, "国家&sku"] == "US|SKU-0"
    assert "product-name" not in unified.columns  # 已知列但只要结果表用到的
    assert list(unified.columns) == OUTPUT_COLS
    assert unmapped == [] and duplicated == {}


def test_unknown_column_is_reported() -> None:
    frame = _frame(**{**_base([FILTER_VALUE]), "神秘新列": [1]})
    _, _, unmapped, _ = normalize_frame(frame)
    assert unmapped == ["神秘新列"]


def test_filter_keeps_only_outlet_rows() -> None:
    frame = normalize_frame(_frame(**_base([FILTER_VALUE, "Edit listing", "lower price"])))[0]
    kept = keep_outlet_rows(frame)
    assert len(kept) == 1 and kept.loc[0, "recommended-action"] == FILTER_VALUE


def test_filter_is_whitespace_and_case_tolerant() -> None:
    frame = normalize_frame(_frame(**_base([" create outlet deal "])))[0]
    assert len(keep_outlet_rows(frame)) == 1


def test_missing_filter_column_raises() -> None:
    frame = _frame(
        **{"文件名": ["x.txt"], "snapshot-date": ["2026-12-07"], "sku": ["S"], "asin": ["A"]}
    )
    with pytest.raises(ValueError, match="缺少关键列"):
        normalize_frame(frame)


# ------------------------------------------------------------------ 整条流程
def _write(path: Path, **columns: list[object]) -> None:
    pd.DataFrame(columns).to_excel(path, index=False, engine="xlsxwriter")


def test_run_outputs_combined_sheet_and_dictionary(tmp_path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    out.mkdir()

    _write(
        src / "fba_inventory US 2026-12-08.xlsx",
        **{
            **_base([FILTER_VALUE, FILTER_VALUE, "Edit listing"]),
            "estimated-storage-cost-next-month": [4.63, 3.42, 1.0],
            "your-price": [23.99, 9.99, 1.0],
            "sales-price": [0, 0, 0],
            "recommended-sales-price": [11.99, 6.64, 0],
            "inv-age-271-to-365-days": [0, 19, 0],
            "inv-age-366-to-455-days": [0, 3, 0],
            "inv-age-456-plus-days": [0, 1, 0],
            "Short term historical days of supply": [0, 495, 0],
            "Long term historical days of supply": [687, 223.5, 0],
        },
    )
    _write(
        src / "fba_inventory AU 2026-12-08.xlsx",
        **{
            "文件名": ["LOL-AU-AU_x.txt", "LOL-AU-AU_y.txt"],
            "snapshot-date": ["2026-12-07", "2026-12-07"],
            "sku": ["SKU-3", "SKU-4"],
            "recommended-action": [FILTER_VALUE, "CreateShippingPlan"],
            "estimated-storage-cost-next-month": [0, 0],
            "your-price": [19.99, 1],
            "recommended-sales-price": [None, None],  # AU 源文件确实没有这一列, 这里模拟空值
            "inv-age-271-to-365-days": [2, 0],
            "inv-age-365-plus-days": [4, 0],
        },
    )

    ctx = RunContext(
        run_id="test",
        app=APP,
        output_dir=out,
        inputs={"input_dir": str(src)},
        inputs_origin={},
        options={},
        emit=lambda event: None,
    )
    run(ctx)

    result = out / OUTPUT_NAME
    assert result.exists()
    book = pd.ExcelFile(result, engine="calamine")
    assert set(book.sheet_names) == {"全部站点", "US", "AU", DICT_SHEET}

    us = book.parse("US")
    au = book.parse("AU")
    assert list(us.columns) == OUTPUT_COLS
    assert list(au.columns) == OUTPUT_COLS
    assert len(us) == 2 and len(au) == 1  # 各筛掉 1 行非 Create Outlet deal
    assert us.loc[1, "inv-age-366-to-455-days"] == 3
    assert au.loc[0, "inv-age-365-plus-days"] == 4
    assert pd.isna(au.loc[0, "inv-age-366-to-455-days"])

    combined = book.parse("全部站点")
    assert list(combined.columns) == OUTPUT_COLS
    assert len(combined) == 3
    assert set(combined["文件名"]) == {"AME-US-NA_x.txt", "LOL-AU-AU_x.txt"}
    assert set(combined["店铺"]) == {"AME-US", "LOL-AU"}
    assert set(combined["国家"]) == {"US", "AU"}
    assert (combined["国家&sku"] == combined["国家"] + "|" + combined["sku"]).all()

    dictionary = book.parse(DICT_SHEET)
    assert list(dictionary.columns) == ["结果列", "原始列名", "US", "AU", "备注"]
    assert len(dictionary) == 20
    assert dictionary.loc[0, "结果列"] == "国家&sku"
    assert pd.isna(dictionary.loc[0, "原始列名"])
    row = dictionary[dictionary["原始列名"] == "inv-age-365-plus-days"].iloc[0]
    assert row["US"] == "" or pd.isna(row["US"])
    assert row["AU"] == "inv-age-365-plus-days"

    book.close()


def test_normalize_file_counts(tmp_path) -> None:
    path = tmp_path / "fba_inventory JP 2026-12-08.xlsx"
    _write(
        path,
        **{
            "文件名": ["T-JP-JP_x.txt", "T-JP-JP_y.txt"],
            "snapshot-date": ["2026-12-07"] * 2,
            "sku": ["SKU-5", "SKU-6"],
            "recommended-action": [FILTER_VALUE, "GoToRestock"],
            "inv-age-365-plus-days": [6, 0],
        },
    )
    item = normalize_file(path)
    assert item.site == "JP" and item.date == "2026-12-08"
    assert item.rows_in == 2 and item.rows_out == 1
    assert "inv-age-366-to-455-days" in item.missing
