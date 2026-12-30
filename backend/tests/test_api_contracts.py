"""契约 v1 的 API 测试: 前端按这里返回的字段写 TS 类型, 所以字段名要逐个卡住。"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from maxtech_backend.main import app

client = TestClient(app)

APP_KEYS = {
    "id",
    "name",
    "tagline",
    "description",
    "icon",
    "order",
    "category",
    "template",
    "slots",
    "outputs",
    "stages",
    "data_sources",
    "run_actions",
    "input_folder",
    "primary_slot",
    "output_dir_name",
    "tidy_patterns",
    "docs",
}
SLOT_KEYS = {
    "id",
    "label",
    "kind",
    "required",
    "default",
    "placeholder",
    "hint",
    "accept",
    "patterns",
    "multiple",
    "min_files",
    "max_files",
    "alternatives",
    "input_modes",
    "options",
}
STAGE_KEYS = {"id", "label", "weight"}
OUTPUT_KEYS = {"id", "label", "filename_pattern", "description", "kind"}
SOURCE_KEYS = {
    "name",
    "channel",
    "patterns",
    "mapping",
    "sheet",
    "all_sheets",
    "latest",
    "required",
    "export_hint",
    "note",
}
RUN_ACTION_KEYS = {"id", "label", "hint"}
SLOT_KINDS = {"folder", "file", "files", "text", "number", "switch", "select"}
TEMPLATES = {"merge", "download"}


def _apps() -> list[dict]:
    response = client.get("/api/apps")
    assert response.status_code == 200
    return response.json()["apps"]


def test_health_has_status_pid_version() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert isinstance(body["pid"], int)
    assert isinstance(body["version"], str) and body["version"]


def test_legacy_health_still_works() -> None:
    """Vite 代理会把 ``/api/health`` 去前缀转发到 ``/health``。"""
    assert client.get("/health").json() == {"status": "ok"}


def test_apps_list_sorted_by_category_then_order() -> None:
    apps = _apps()
    assert apps, "至少要注册一个应用"
    keys = [(item["category"], item["order"]) for item in apps]
    assert keys == sorted(keys)
    assert {
        "relation_table",
        "three_in_one",
        "sales_comparison_jijia",
        "sales_comparison_lingxing",
    } <= {item["id"] for item in apps}


@pytest.mark.parametrize(
    "app_id",
    ["relation_table", "three_in_one", "sales_comparison_jijia", "sales_comparison_lingxing"],
)
def test_app_detail_matches_list_item(app_id: str) -> None:
    detail = client.get(f"/api/apps/{app_id}")
    assert detail.status_code == 200
    listed = next(item for item in _apps() if item["id"] == app_id)
    assert detail.json() == listed


def test_apps_fields_complete() -> None:
    for spec in _apps():
        assert set(spec) == APP_KEYS, spec["id"]
        assert spec["template"] in TEMPLATES, spec["id"]
        assert spec["docs"].keys() == {"guide_url", "input_example", "output_example"}
        assert spec["docs"]["guide_url"] == f"/docs/{spec['id']}"
        for slot in spec["slots"]:
            assert set(slot) == SLOT_KEYS, (spec["id"], slot["id"])
            assert slot["kind"] in SLOT_KINDS, slot["kind"]
            for list_key in ("accept", "patterns", "alternatives", "input_modes", "options"):
                assert isinstance(slot[list_key], list), (slot["id"], list_key)
        for output in spec["outputs"]:
            assert set(output) == OUTPUT_KEYS, (spec["id"], output["id"])
        for source in spec["data_sources"]:
            assert set(source) == SOURCE_KEYS, (spec["id"], source["name"])
            assert isinstance(source["patterns"], list)
            assert isinstance(source["mapping"], dict)
        for action in spec["run_actions"]:
            assert set(action) == RUN_ACTION_KEYS


def test_apps_stage_weights_sum_to_100() -> None:
    for spec in _apps():
        stages = spec["stages"]
        assert stages, spec["id"]
        for stage in stages:
            assert set(stage) == STAGE_KEYS, (spec["id"], stage["id"])
        assert sum(stage["weight"] for stage in stages) == 100, spec["id"]


@pytest.mark.parametrize(
    ("app_id", "source_name", "pattern"),
    [
        ("sales_comparison_jijia", "销售表现", "*销售表现*MSKU*.xlsx"),
        ("sales_comparison_lingxing", "产品表现", "产品表现*MSKU*.xlsx"),
    ],
)
def test_sales_comparison_split_app_contract(app_id: str, source_name: str, pattern: str) -> None:
    spec = client.get(f"/api/apps/{app_id}").json()
    assert [slot["id"] for slot in spec["slots"]] == ["input_dir"]
    assert spec["slots"][0]["patterns"] == ["关系表-*.xlsx", pattern]
    assert spec["input_folder"] == "销量对比"
    assert spec["output_dir_name"] == "销量对比"
    assert spec["tidy_patterns"] == ["关系表-*.xlsx", pattern]
    assert [source["name"] for source in spec["data_sources"]] == ["关系表", source_name]
    assert spec["data_sources"][1]["patterns"] == [pattern]
    doc = client.get(f"/api/docs/{app_id}")
    assert doc.status_code == 200
    assert doc.json()["id"] == app_id


def test_three_in_one_scan_source_is_single_workbook() -> None:
    spec = client.get("/api/apps/three_in_one").json()
    assert [source["name"] for source in spec["data_sources"]] == ["三合一"]
    source = spec["data_sources"][0]
    assert source["patterns"] == ["三合一-*.xlsx"]
    assert source["sheet"] == ""


def test_sales_comparison_split_apps_share_template() -> None:
    jijia = client.get("/api/apps/sales_comparison_jijia").json()
    lingxing = client.get("/api/apps/sales_comparison_lingxing").json()

    assert jijia["name"] == "销量对比-积加"
    assert lingxing["name"] == "销量对比-领星"
    assert jijia["outputs"] == lingxing["outputs"]
    assert jijia["slots"][0]["label"] == lingxing["slots"][0]["label"]
    for spec in (jijia, lingxing):
        assert "关系表-*.xlsx" in spec["slots"][0]["hint"]
        assert "4 个周期文件" in spec["slots"][0]["hint"]
    assert [stage["id"] for stage in jijia["stages"]] == [
        stage["id"] for stage in lingxing["stages"]
    ]
    assert [stage["weight"] for stage in jijia["stages"]] == [
        stage["weight"] for stage in lingxing["stages"]
    ]
    assert (
        jijia["docs"]["output_example"]["artifacts"][0]
        == (lingxing["docs"]["output_example"]["artifacts"][0])
    )
    assert jijia["docs"]["output_example"]["note"] == (lingxing["docs"]["output_example"]["note"])
    shared_description = (
        "**关系表必须人工维护**：不是「关系表」应用生成的 relation_table-*.xlsx"
        "（那个 schema 没有 国家 / 产品类目 / 运营 / 组别，销量对比读不到）。"
    )
    assert shared_description in jijia["description"]
    assert shared_description in lingxing["description"]


def test_old_sales_comparison_app_is_removed() -> None:
    assert client.get("/api/apps/sales_comparison").status_code == 404


def test_unknown_app_is_404() -> None:
    assert client.get("/api/apps/unknown").status_code == 404


def test_config_shape() -> None:
    body = client.get("/api/config").json()
    assert set(body) == {"workspace", "max_concurrent", "upload_limits"}
    assert set(body["upload_limits"]) == {"max_file_bytes", "max_batch_bytes", "expire_hours"}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/api/runs"),
        ("POST", "/api/runs/preflight"),
        ("POST", "/api/uploads"),
        ("POST", "/api/workspace"),
    ],
)
def test_write_without_client_header_is_400(method: str, path: str) -> None:
    response = client.request(method, path)
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "E_BAD_CLIENT"


def test_write_with_client_header_reaches_route() -> None:
    """带头的写请求应进入真实路由并由请求体校验拒绝。"""
    response = client.post("/api/runs", headers={"X-Tool-Web": "1"})
    assert response.status_code == 422


def test_cors_allows_vite_dev_origin_only() -> None:
    ok = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5173"})
    assert ok.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    other = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in other.headers
