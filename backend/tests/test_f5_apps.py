"""业务迁移第一批三个应用的端到端冒烟测试。"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from maxtech_backend.apps import (
    relation_table,
    sales_comparison_jijia,
    sales_comparison_lingxing,
    three_in_one,
)
from maxtech_backend.execution import RunContext
from maxtech_backend.utils.excel import ExcelTool


def _run(app, tmp_path: Path, inputs: dict):
    output_dir = tmp_path / "out"
    ctx = RunContext(
        run_id="test-f5",
        app=app,
        output_dir=output_dir,
        inputs=inputs,
        inputs_origin={},
        options={},
        emit=lambda _event: None,
    )
    app.run(ctx)
    return output_dir


def _read_sheets(path: Path) -> dict[str, pd.DataFrame]:
    with ExcelTool(path) as book:
        return {name: book.read_sheet(name) for name in book.sheet_names()}


def test_relation_table_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "关系表"
    input_dir.mkdir()
    listing = pd.DataFrame(
        [
            {
                "店铺": "ProCase-US",
                "国家": "美国",
                "ASIN": "B0CXXXX1",
                "MSKU": "PC-IP15-BK",
                "SKU": "PC-IP15-BK",
                "SPU": "SPU-IP15",
                "分类": "手机壳",
                "亚马逊品牌": "ProCase",
            }
        ]
    )
    (input_dir / "Listing20261123-1.xlsx").write_bytes(ExcelTool.write({"Listing": listing}))

    output_dir = _run(relation_table.APP, tmp_path, {"input_dir": str(input_dir)})
    result = next(output_dir.glob("relation_table-*.xlsx"))
    sheets = _read_sheets(result)

    assert list(sheets) == ["MSKU汇总", "Listing"]
    summary = sheets["MSKU汇总"]
    assert list(summary.columns) == [
        "店铺&MSKU",
        "站点&MSKU",
        "店铺",
        "站点",
        "ASIN",
        "MSKU",
        "SKU",
        "SPU",
        "品类",
        "品牌",
    ]
    assert summary.shape == (1, 10)
    assert summary.loc[0, "站点"] == "US"
    assert summary.loc[0, "品类"] == "手机壳"


def test_three_in_one_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "三合一合并"
    input_dir.mkdir()
    base = {
        "站点": "US",
        "SPU": "SPU-IP15",
        "SKU": "SKU-IP15",
        "店铺": "ProCase-US",
        "国家": "美国",
        "小类": "手机壳",
        "备注": "",
    }
    workbook = {
        "利润": pd.DataFrame([{**base, "周期1": -10, "周期2": 2}]),
        "销量": pd.DataFrame([{**base, "周期1": 5, "周期2": 3}]),
        "销额": pd.DataFrame([{**base, "周期1": 7, "周期2": 4}]),
    }
    (input_dir / "三合一-测试.xlsx").write_bytes(ExcelTool.write(workbook))

    output_dir = _run(three_in_one.APP, tmp_path, {"input_dir": str(input_dir)})
    result = next(output_dir.glob("三合一-测试-合并结果.xlsx"))
    sheets = _read_sheets(result)

    assert list(sheets) == ["站点SPU汇总"]
    merged = sheets["站点SPU汇总"]
    assert list(merged.columns) == ["站点", "SPU", "周期1", "周期2"]
    assert merged.shape == (1, 4)
    assert merged.loc[0, ["周期1", "周期2"]].tolist() == [22, 9]


def _sales_inputs(tmp_path: Path, source: str) -> dict:
    input_dir = tmp_path / "销量对比"
    input_dir.mkdir()
    relation = pd.DataFrame(
        [
            {
                "国家": "US",
                "MSKU": "M1",
                "SKU": "S1",
                "SPU": "SPU1",
                "产品类目": "品类1",
                "运营": "运营1",
                "组别": "深圳",
            },
            {
                "国家": "US",
                "MSKU": "M2",
                "SKU": "S2",
                "SPU": "SPU2",
                "产品类目": "品类2",
                "运营": "运营2",
                "组别": "其他",
            },
        ]
    )
    (input_dir / "关系表-测试.xlsx").write_bytes(ExcelTool.write({"关系表": relation}))

    periods = [
        "2026-10-01",
        "2026-09-24",
        "2025-10-01",
        "2025-09-24",
    ]
    for period in periods:
        day = period.replace("-", ".")
        if source == "jijia":
            rows = [
                {
                    "日期": period,
                    "国家": "US",
                    "MSKU": msku,
                    "SKU": "",
                    "SPU": "",
                    "品类": "",
                    "销售负责人": "",
                    "销量": 10,
                    "销售额": 100,
                    "广告花费": -10,
                    "销售净毛利": 20,
                    "小类排名": 5,
                }
                for msku in ("M1", "M2")
            ]
            name = f"销售表现MSKU-{day}~10.07.xlsx"
            sheet = "按月导出"
        else:
            rows = [
                {
                    "日期": period,
                    "国家": "美国",
                    "MSKU": msku,
                    "SKU": "",
                    "SPU": "",
                    "销量": 10,
                    "销售额": 100,
                    "广告花费": 10,
                    "订单毛利润": 20,
                    "小类排名": 5,
                    "负责人": "",
                    "一级分类": "",
                }
                for msku in ("M1", "M2")
            ]
            name = f"产品表现 MSKU 月 {day}-{day[:4]}.10.07 全站.xlsx"
            sheet = "sheet1"
        (input_dir / name).write_bytes(ExcelTool.write({sheet: pd.DataFrame(rows)}))

    return {"input_dir": str(input_dir)}


@pytest.mark.parametrize(
    ("app_module", "source"),
    [
        (sales_comparison_jijia, "jijia"),
        (sales_comparison_lingxing, "lingxing"),
    ],
    ids=["jijia", "lingxing"],
)
def test_sales_comparison_end_to_end(tmp_path: Path, app_module, source: str) -> None:
    output_dir = _run(
        app_module.APP,
        tmp_path,
        _sales_inputs(tmp_path, source),
    )
    result = output_dir / "销量对比-结果.xlsx"
    matched = output_dir / "销量对比-匹配明细.xlsx"

    assert result.is_file()
    assert matched.is_file()
    assert list(_read_sheets(result)) == [
        "深圳-重点关注_环比",
        "深圳-重点关注_同比",
        "深圳-辅助表",
        "其他-重点关注_环比",
        "其他-重点关注_同比",
        "其他-辅助表",
    ]
    detail = _read_sheets(matched)
    assert list(detail) == ["匹配明细"]
    assert detail["匹配明细"].shape[0] == 8


def test_sales_comparison_apps_preflight_use_their_own_profile(tmp_path: Path) -> None:
    input_dir = tmp_path / "销量对比"
    input_dir.mkdir()
    relation = pd.DataFrame(
        [
            {
                "国家": "US",
                "MSKU": "M1",
                "SKU": "S1",
                "SPU": "SPU1",
                "产品类目": "品类1",
                "运营": "运营1",
                "组别": "深圳",
            }
        ]
    )
    (input_dir / "关系表-测试.xlsx").write_bytes(ExcelTool.write({"关系表": relation}))
    (input_dir / "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx").write_bytes(b"")

    jijia = sales_comparison_jijia.APP.preflight({"input_dir": str(input_dir)})
    lingxing = sales_comparison_lingxing.APP.preflight({"input_dir": str(input_dir)})

    assert jijia["ok"] is False
    assert next(c for c in jijia["checks"] if c["slot_id"] == "sales_files")["level"] == "error"
    assert lingxing["ok"] is True
    assert next(c for c in lingxing["checks"] if c["slot_id"] == "sales_files")["level"] == "warn"
    assert [source["name"] for source in jijia["sources"]] == ["关系表", "销售表现"]
    assert [source["name"] for source in lingxing["sources"]] == ["关系表", "产品表现"]
