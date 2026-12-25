"""HTTP 契约冒烟: 路径、方法、状态码与 SPA 兜底。

这是前端 ``static/js`` 依赖的边界 —— 拆 web 层时路径与错误码一个都不能变。
测试不进 lifespan(不用 ``with TestClient``): 避免在真实工作目录下建目录。
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from web.main import app

client = TestClient(app)

APP_IDS = {
    "relation_table",
    "sales_comparison",
    "sales_comparison_lingxing",
    "three_in_one",
    "fba_inventory",
    "fba_inventory_health_report",
    "inventory_summary",
    "outlet_recommendation",
    "outlet_split",
    "lingxing_download",
    "operation_table",
    "c_product",
}


def test_health() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["version"]


def test_apps_listing() -> None:
    response = client.get("/api/apps")
    assert response.status_code == 200
    ids = {item["id"] for item in response.json()["apps"]}
    assert ids == APP_IDS


def test_workspace_payload_shape() -> None:
    response = client.get("/api/workspace")
    assert response.status_code == 200
    body = response.json()
    for key in ("root", "exists", "dirs", "outputs_dir", "outputs_name", "siblings", "recent"):
        assert key in body
    for item in body["dirs"]:
        assert {"folder", "path", "exists", "apps", "app_names"} <= set(item)


def test_write_requires_client_header() -> None:
    response = client.post("/api/workspace", json={"ensure_only": True})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "E_BAD_CLIENT"


def test_unknown_api_returns_404() -> None:
    response = client.get("/api/not-exists")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "E_NOT_FOUND"


def test_spa_fallback_serves_index() -> None:
    response = client.get("/some/frontend/route")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_fs_list_returns_drives() -> None:
    response = client.get("/api/fs/list")
    assert response.status_code == 200
    body = response.json()
    assert body["path"] == ""
    assert body["entries"]


def test_static_assets_are_not_cached() -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache, must-revalidate"
