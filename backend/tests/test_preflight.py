"""预检报告的结构契约: 4 个工具必须返回同一套骨架。

这份骨架是 web 层与业务层之间唯一的接口(前端按字段名渲染数据准备页),
字段一旦漂移页面就白屏, 所以逐字段断言, 而不只是断言 ``ok``。
"""

from __future__ import annotations

from functools import partial

import pytest

from maxtech_backend.tools.fba_inventory_health_report import pipeline as inventory_pipeline
from maxtech_backend.tools.relation_table import pipeline as relation_pipeline
from maxtech_backend.tools.sales_comparison import pipeline as sales_pipeline
from maxtech_backend.tools.sales_comparison.adapters import JIJIA, LINGXING
from maxtech_backend.tools.three_in_one import pipeline as three_pipeline

PIPELINES = [
    ("relation_table", relation_pipeline.preflight),
    ("sales_comparison_jijia", partial(sales_pipeline.preflight, profile=JIJIA)),
    ("sales_comparison_lingxing", partial(sales_pipeline.preflight, profile=LINGXING)),
    ("three_in_one", three_pipeline.preflight),
    ("fba_inventory_health_report", inventory_pipeline.preflight),
]

REPORT_KEYS = {"ok", "checks", "sources", "ready_count", "source_count", "warnings", "estimate"}
CHECK_KEYS = {
    "slot_id",
    "ok",
    "level",
    "message",
    "matched_files",
    "missing_patterns",
    "missing_labels",
}
SOURCE_KEYS = {"channel", "name", "patterns", "sheet", "latest", "files", "status", "file_count"}
ESTIMATE_KEYS = {"file_count", "estimated_rows", "last_elapsed_sec"}
ITEM_KEYS = {
    "name",
    "path",
    "size_bytes",
    "estimated_rows",
    "estimated",
    "source",
    "format",
    "origin",
}


@pytest.mark.parametrize(("app_id", "preflight"), PIPELINES)
def test_missing_dir_reports_same_skeleton(app_id: str, preflight, tmp_path) -> None:
    report = preflight({"input_dir": str(tmp_path / "not-exists")})

    assert set(report) == REPORT_KEYS, app_id
    assert report["ok"] is False, app_id
    assert report["checks"], f"{app_id}: 至少要有一条检查项"
    for check in report["checks"]:
        assert set(check) == CHECK_KEYS, app_id
        assert check["level"] in {"ok", "warn", "error"}, app_id
    for source in report["sources"]:
        assert set(source) == SOURCE_KEYS, app_id
        assert source["status"] in {"ok", "missing"}, app_id
        assert source["file_count"] == len(source["files"]), app_id
    assert set(report["estimate"]) == ESTIMATE_KEYS, app_id
    assert report["source_count"] == len(report["sources"]), app_id
    assert report["ready_count"] <= report["source_count"], app_id


@pytest.mark.parametrize(("app_id", "preflight"), PIPELINES)
def test_empty_dir_is_not_ok(app_id: str, preflight, tmp_path) -> None:
    report = preflight({"input_dir": str(tmp_path)})

    assert report["ok"] is False, app_id
    assert any(check["level"] == "error" for check in report["checks"]), app_id


def test_sales_comparison_matched_files_have_item_shape(tmp_path) -> None:
    (tmp_path / "关系表-2026.10.xlsx").write_bytes(b"")
    report = sales_pipeline.preflight({"input_dir": str(tmp_path)})

    items = [item for source in report["sources"] for item in source["files"]]
    assert items, "空文件也应被列为匹配文件"
    for item in items:
        assert set(item) == ITEM_KEYS
        assert item["format"] == "xlsx"


def test_sales_comparison_profiles_only_match_their_own_files(tmp_path) -> None:
    (tmp_path / "关系表-2026.10.xlsx").write_bytes(b"")
    (tmp_path / "销售表现MSKU-2026.11.30~12.06.xlsx").write_bytes(b"")
    (tmp_path / "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx").write_bytes(b"")

    jijia = sales_pipeline.preflight({"input_dir": str(tmp_path)}, profile=JIJIA)
    lingxing = sales_pipeline.preflight({"input_dir": str(tmp_path)}, profile=LINGXING)

    def names(report: dict) -> list[str]:
        return [item["name"] for source in report["sources"] for item in source["files"]]

    assert names(jijia) == ["关系表-2026.10.xlsx", "销售表现MSKU-2026.11.30~12.06.xlsx"]
    assert names(lingxing) == [
        "关系表-2026.10.xlsx",
        "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx",
    ]
    assert [source["name"] for source in jijia["sources"]] == ["关系表", "销售表现"]
    assert [source["name"] for source in lingxing["sources"]] == ["关系表", "产品表现"]


def test_relation_table_matched_files_have_item_shape(tmp_path) -> None:
    (tmp_path / "Listing-1.xlsx").write_bytes(b"")
    report = relation_pipeline.preflight({"input_dir": str(tmp_path)})

    items = [item for source in report["sources"] for item in source["files"]]
    assert items
    for item in items:
        assert set(item) == ITEM_KEYS
        assert item["origin"] == "project"
        assert item["estimated_rows"] is None  # 空 xlsx 估不出行数


def test_three_in_one_matched_files_have_item_shape(tmp_path) -> None:
    (tmp_path / "三合一-1.xlsx").write_bytes(b"")
    report = three_pipeline.preflight({"input_dir": str(tmp_path)})

    items = report["sources"][0]["files"]
    assert items
    assert set(items[0]) == ITEM_KEYS
    assert items[0]["format"] == "xlsx"
    assert items[0]["estimated"] is False


def test_inventory_health_report_matched_files_have_item_shape(tmp_path) -> None:
    path = tmp_path / "AME-US-NA_库存状况报告_FBA Inventory Health Report_2026-11-26 23_59_59.txt"
    path.write_text("a\tb\n1\t2\n", encoding="utf-8")
    report = inventory_pipeline.preflight({"input_dir": str(tmp_path)})

    items = report["sources"][0]["files"]
    assert items
    assert set(items[0]) == ITEM_KEYS
    assert items[0]["format"] == "txt"
    assert items[0]["source"] == "亚马逊后台/库存状况报告"
    assert items[0]["estimated_rows"] == 1  # 2 行减表头
