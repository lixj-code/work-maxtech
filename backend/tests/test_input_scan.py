"""工作目录扫描接口: 销量对比数据准备页直接读取本地目录的匹配文件。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from maxtech_backend import inputs as inputs_mod
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.apps import sales_comparison_jijia, sales_comparison_lingxing
from maxtech_backend.main import app

client = TestClient(app)


def _make_input_dir(tmp_path):
    folder = tmp_path / "销量对比"
    folder.mkdir()
    (folder / "关系表-2026.12.01 - 终.xlsx").write_bytes(b"")
    (folder / "销售表现MSKU-2026.11.30~12.06.xlsx").write_bytes(b"")
    (folder / "销售表现MSKU-2026.11.23~11.29.xlsx").write_bytes(b"")
    (folder / "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx").write_bytes(b"")
    # Excel 打开文件时生成的锁文件必须被排除
    (folder / "~$销售表现MSKU-2026.11.30~12.06.xlsx").write_bytes(b"")
    (folder / "~$产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx").write_bytes(b"")
    (folder / "无关文件.xlsx").write_bytes(b"")
    return folder


def test_scan_jijia_matches_own_sources_and_skips_temp_files(tmp_path) -> None:
    folder = _make_input_dir(tmp_path)

    result = inputs_mod.scan_app_input(sales_comparison_jijia.APP, workspace_root=tmp_path)

    assert result["app_id"] == "sales_comparison_jijia"
    assert result["folder"] == "销量对比"
    assert result["workspace_root"] == str(tmp_path)
    assert result["path"] == str(folder)
    assert result["exists"] is True

    names = [item["name"] for item in result["files"]]
    assert names == [
        "关系表-2026.12.01 - 终.xlsx",
        "销售表现MSKU-2026.11.23~11.29.xlsx",
        "销售表现MSKU-2026.11.30~12.06.xlsx",
    ]
    assert not any(name.startswith("~$") for name in names)
    assert "无关文件.xlsx" not in names

    sources = {item["name"]: item for item in result["sources"]}
    assert set(sources) == {"关系表", "销售表现"}
    assert sources["关系表"]["ready"] is True
    assert sources["关系表"]["count"] == 1
    assert sources["销售表现"]["ready"] is True
    assert sources["销售表现"]["count"] == 2

    by_name = {item["name"]: item for item in result["files"]}
    assert by_name["关系表-2026.12.01 - 终.xlsx"]["sources"] == ["关系表"]
    assert by_name["销售表现MSKU-2026.11.30~12.06.xlsx"]["sources"] == ["销售表现"]
    assert by_name["销售表现MSKU-2026.11.30~12.06.xlsx"]["size_bytes"] == 0
    assert by_name["销售表现MSKU-2026.11.30~12.06.xlsx"]["modified_at"]


def test_scan_lingxing_matches_own_sources(tmp_path) -> None:
    folder = _make_input_dir(tmp_path)

    result = inputs_mod.scan_app_input(sales_comparison_lingxing.APP, workspace_root=tmp_path)

    assert result["app_id"] == "sales_comparison_lingxing"
    assert result["folder"] == "销量对比"
    assert result["path"] == str(folder)
    names = [item["name"] for item in result["files"]]
    assert names == [
        "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx",
        "关系表-2026.12.01 - 终.xlsx",
    ]
    sources = {item["name"]: item for item in result["sources"]}
    assert set(sources) == {"关系表", "产品表现"}
    assert sources["关系表"]["count"] == 1
    assert sources["产品表现"]["ready"] is True
    assert sources["产品表现"]["count"] == 1
    by_name = {item["name"]: item for item in result["files"]}
    assert by_name["产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx"]["sources"] == ["产品表现"]


def test_scan_missing_directory_returns_empty_sources(tmp_path) -> None:
    result = inputs_mod.scan_app_input(sales_comparison_jijia.APP, workspace_root=tmp_path)

    assert result["exists"] is False
    assert result["files"] == []
    assert result["sources"]
    assert all(item["ready"] is False and item["count"] == 0 for item in result["sources"])


def test_scan_endpoint_uses_runtime_workspace(tmp_path) -> None:
    _make_input_dir(tmp_path)
    runtime = get_runtime()
    previous = runtime.config.workspace
    runtime.config.workspace = str(tmp_path)
    try:
        response = client.get("/api/apps/sales_comparison_jijia/input-scan")
        lingxing_response = client.get("/api/apps/sales_comparison_lingxing/input-scan")
    finally:
        runtime.config.workspace = previous

    assert response.status_code == 200
    body = response.json()
    assert body["app_id"] == "sales_comparison_jijia"
    assert body["exists"] is True
    assert body["path"] == str(tmp_path / "销量对比")
    assert len(body["files"]) == 3
    assert {item["name"] for item in body["sources"]} == {"关系表", "销售表现"}

    assert lingxing_response.status_code == 200
    lingxing_body = lingxing_response.json()
    assert lingxing_body["app_id"] == "sales_comparison_lingxing"
    assert len(lingxing_body["files"]) == 2
    assert {item["name"] for item in lingxing_body["sources"]} == {"关系表", "产品表现"}


def test_scan_endpoint_unknown_app_is_404() -> None:
    response = client.get("/api/apps/unknown/input-scan")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "E_APP_NOT_FOUND"


def test_sales_comparison_local_dir_resolves_without_upload(tmp_path) -> None:
    folder = _make_input_dir(tmp_path)

    for app_spec in (sales_comparison_jijia.APP, sales_comparison_lingxing.APP):
        resolved, origin, _ = inputs_mod.resolve_inputs(app_spec, {"input_dir": str(folder)})

        assert resolved["input_dir"] == str(folder)
        assert origin["input_dir"] == "path"
        assert set(resolved) == {"input_dir"}
