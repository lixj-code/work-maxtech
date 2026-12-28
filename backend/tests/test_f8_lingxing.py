"""F8 领星 ERP 导出: 注册、preview 零网络、run_actions 下载闭环、同账号串行约束。

全部用 mock / tmp_path, 不启动真实浏览器、不连接领星、不碰真实账号数据。
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lingxing_download import browser, export_center, web_task
from lingxing_download import runner as lx_runner
from maxtech_backend import config as config_mod
from maxtech_backend import registry
from maxtech_backend.api import deps as deps_mod
from maxtech_backend.apps import lingxing_download as app_mod
from maxtech_backend.config import Config
from maxtech_backend.main import app as fastapi_app
from maxtech_backend.runner import Runner
from maxtech_backend.runtime import Runtime


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """隔离的运行时 + TestClient; runner.submit 只记录 run_id 不派生子进程。"""
    monkeypatch.setattr(config_mod, "RUNS_DIR", tmp_path / "state" / "runs")
    monkeypatch.setattr(config_mod, "UPLOADS_DIR", tmp_path / "state" / "uploads")
    monkeypatch.setattr(config_mod, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(config_mod, "CONFIG_PATH", tmp_path / "state" / "config.json")
    monkeypatch.delenv("WB_OUTPUTS_DIR", raising=False)

    workspace = tmp_path / "ws"
    workspace.mkdir(parents=True, exist_ok=True)
    cfg = Config(workspace=str(workspace), max_concurrent=4)

    rt = Runtime(cfg)
    submitted: list[str] = []
    monkeypatch.setattr(rt.runner, "submit", lambda run_id: submitted.append(run_id))
    deps_mod.set_runtime(rt)

    def _no_net(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("测试不应启动浏览器或 Playwright")

    monkeypatch.setattr(web_task, "sync_playwright", _no_net)
    monkeypatch.setattr(browser, "open_logged_in", _no_net)
    monkeypatch.setattr(browser, "launch", _no_net)
    monkeypatch.setattr(lx_runner, "run", _no_net)

    # preview 专门卡「绝不碰外网」: 只允许 TestClient 事件循环自用的 loopback socketpair
    real_connect = socket.socket.connect

    def _only_loopback(self_sock: socket.socket, address: Any, *_a: Any, **_k: Any) -> None:
        if isinstance(address, tuple) and str(address[0]) in ("127.0.0.1", "::1", "localhost"):
            return real_connect(self_sock, address)
        raise AssertionError(f"preview 不应发起网络连接: {address!r}")

    monkeypatch.setattr(socket.socket, "connect", _only_loopback)

    client = TestClient(fastapi_app)
    yield {"client": client, "rt": rt, "submitted": submitted, "ws": workspace}
    deps_mod.reset_runtime()
    registry.reload()


def _seed_submit_run(env: dict[str, Any], tmp_path: Path, **overrides: Any) -> str:
    app = registry.get_app("lingxing_download")
    rt: Runtime = env["rt"]
    manifest = tmp_path / "ws" / "tasks_20261228_101000.json"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text("[]", encoding="utf-8")

    run = rt.store.create(
        run_id=overrides.get("run_id", "seed0001"),
        app=app,
        inputs=overrides.get(
            "inputs",
            {
                "jobs": web_task.JOB_SALES_WEEK,
                "sites": web_task.DEFAULT_SITES,
                "mode": web_task.MODE_SUBMIT,
                "browser": web_task.BROWSER_BACKSTAGE,
            },
        ),
        inputs_resolved={},
        input_mode="path",
        staging=None,
        options={},
        output_dir=tmp_path / "ws" / "outputs" / "lingxing-test",
    )
    run_id = run["run_id"]
    if "artifacts" in overrides:
        for artifact in overrides["artifacts"]:
            rt.store.apply_event(run_id, {"type": "artifact", **artifact})
    else:
        rt.store.apply_event(
            run_id,
            {
                "type": "artifact",
                "artifact_id": "art00001",
                "filename": manifest.name,
                "path": str(manifest),
                "kind": "dump",
            },
        )
    rt.store.finish(run_id, status=overrides.get("status", "succeeded"))
    return run_id


# ------------------------------------------------------------------ 注册与文档
def test_f8_registry_contract_and_docs(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    app = registry.get_app("lingxing_download")

    assert app.total_weight == 100
    assert app.template == "download"
    assert app.preview is not None
    assert [a.id for a in app.run_actions] == ["download"]
    assert app.run is web_task.run

    resp = client.get("/api/apps/lingxing_download")
    assert resp.status_code == 200
    data = resp.json()
    assert data["template"] == "download"
    assert data["run_actions"] == [
        {
            "id": "download",
            "label": "下载",
            "hint": "按这份清单把已生成的报告下到同一个输出目录",
        }
    ]
    assert sum(s["weight"] for s in data["stages"]) == 100

    apps_resp = client.get("/api/apps").json()["apps"]
    assert any(item["id"] == "lingxing_download" for item in apps_resp)

    doc = client.get("/api/docs/lingxing_download")
    assert doc.status_code == 200
    assert "领星" in doc.json()["markdown"]


def test_download_button_only_for_succeeded_submit_with_manifest() -> None:
    base: dict[str, Any] = {
        "status": "succeeded",
        "inputs": {"mode": web_task.MODE_SUBMIT, "jobs": "关系表", "sites": "US,JP"},
        "artifacts": [{"filename": "tasks_a.json", "path": "/tmp/tasks_a.json"}],
    }
    inputs = app_mod._download_inputs(base)
    assert inputs is not None
    assert inputs["mode"] == web_task.MODE_DOWNLOAD
    assert inputs["manifest"] == "/tmp/tasks_a.json"

    for bad in (
        {**base, "status": "running"},
        {**base, "status": "failed"},
        {**base, "inputs": {**base["inputs"], "mode": web_task.MODE_FULL}},
        {**base, "artifacts": []},
    ):
        assert app_mod._download_inputs(bad) is None


# ------------------------------------------------------------------ preview
def test_preview_never_touches_network_or_browser(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    resp = client.post(
        "/api/apps/lingxing_download/preview",
        json={"inputs": {"jobs": "运营表,销量统计", "sites": "US,JP", "sales_sites": "US"}},
        headers={"X-Tool-Web": "1"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert set(data["jobs"]) == {"运营表", "销量统计"}
    assert data["total"] == 4 + 1  # 运营表 2 站 × (1 ASIN + 1 Listing) + 销量统计 US 1 份
    by_id = {g["id"]: g for g in data["groups"]}
    assert len(by_id) == 5
    assert by_id["运营表"]["count"] == 4
    assert all(item["file"].endswith(".xlsx") for g in data["groups"] for item in g["files"])


def test_preview_invalid_site_returns_400_and_unknown_app_404(env: dict[str, Any]) -> None:
    client: TestClient = env["client"]
    bad = client.post(
        "/api/apps/lingxing_download/preview",
        json={"inputs": {"sites": "XX_UNKNOWN"}},
        headers={"X-Tool-Web": "1"},
    )
    assert bad.status_code == 400

    missing = client.post(
        "/api/apps/not_exist/preview",
        json={"inputs": {}},
        headers={"X-Tool-Web": "1"},
    )
    assert missing.status_code == 404


def test_preview_route_supports_apps_without_preview_hook(monkeypatch: pytest.MonkeyPatch) -> None:
    from maxtech_backend.specs import AppSpec, StageSpec

    stub = AppSpec(
        id="stub_no_preview",
        name="stub",
        tagline="",
        description="",
        icon="",
        order=1,
        slots=(),
        outputs=(),
        stages=(StageSpec("s", "s", 100),),
        input_example={},
        output_example={},
        run=lambda ctx: None,
    )
    monkeypatch.setattr(registry, "_APPS", {"stub_no_preview": stub})
    client = TestClient(fastapi_app)
    resp = client.post(
        "/api/apps/stub_no_preview/preview",
        json={"inputs": {}},
        headers={"X-Tool-Web": "1"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"groups": []}


# ------------------------------------------------------------------ run_actions
def test_run_action_starts_download_run_in_same_output_dir(
    env: dict[str, Any], tmp_path: Path
) -> None:
    client: TestClient = env["client"]
    rt: Runtime = env["rt"]
    run_id = _seed_submit_run(env, tmp_path)

    detail = client.get(f"/api/runs/{run_id}").json()
    assert detail["actions"][0]["id"] == "download"

    listed = client.get("/api/runs", params={"app_id": "lingxing_download"}).json()["runs"]
    assert listed[0]["actions"][0]["id"] == "download"

    resp = client.post(
        f"/api/runs/{run_id}/actions/download",
        json={},
        headers={"X-Tool-Web": "1"},
    )
    assert resp.status_code == 201
    new_run = resp.json()
    new_id = new_run["run_id"]
    assert new_id != run_id
    assert new_run["app_id"] == "lingxing_download"
    assert new_run["output_dir"] == detail["output_dir"]
    assert new_run["inputs"]["mode"] == web_task.MODE_DOWNLOAD
    assert new_run["inputs"]["manifest"].endswith("tasks_20261228_101000.json")
    assert new_run["inputs_resolved"]["manifest"] == new_run["inputs"]["manifest"]
    # 下载任务本身不再出现「下载」按钮
    assert new_run["actions"] == []
    assert env["submitted"][-1] == new_id
    assert rt.store.get(new_id)["status"] == "pending"


def test_run_action_rejects_unavailable_or_unknown_action(
    env: dict[str, Any], tmp_path: Path
) -> None:
    client: TestClient = env["client"]
    run_id = _seed_submit_run(env, tmp_path, run_id="fail0001", status="failed")
    resp = client.post(
        f"/api/runs/{run_id}/actions/download",
        json={},
        headers={"X-Tool-Web": "1"},
    )
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "E_ACTION_UNAVAILABLE"

    ok_id = _seed_submit_run(env, tmp_path, run_id="ok000001")
    bad_action = client.post(
        f"/api/runs/{ok_id}/actions/nonexistent",
        json={},
        headers={"X-Tool-Web": "1"},
    )
    assert bad_action.status_code == 400
    assert bad_action.json()["error"]["code"] == "E_ACTION_NOT_FOUND"

    missing = client.post(
        "/api/runs/does_not_exist/actions/download",
        json={},
        headers={"X-Tool-Web": "1"},
    )
    assert missing.status_code == 404


# ------------------------------------------------------------------ 同账号串行
def test_lingxing_runs_are_serial_per_erp_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config_mod, "RUNS_DIR", tmp_path / "runs")
    from maxtech_backend.event_bus import EventBus
    from maxtech_backend.store import RunStore

    store = RunStore(EventBus())
    cfg = Config(workspace=str(tmp_path), max_concurrent=4)
    r = Runner(store, cfg)

    started: list[str] = []

    def fake_start(run_id: str) -> None:
        # 模拟子进程拉起成功且不立即结束: 放进 _procs 占用并发位
        started.append(run_id)
        r._procs[run_id] = object()  # type: ignore[assignment]

    monkeypatch.setattr(r, "_start", fake_start)

    app = registry.get_app("lingxing_download")
    other_app = registry.get_app("sales_comparison")

    def add_run(run_id: str, target_app: Any) -> None:
        store.create(
            run_id=run_id,
            app=target_app,
            inputs={},
            inputs_resolved={},
            input_mode="path",
            staging=None,
            options={},
            output_dir=tmp_path / run_id,
        )

    add_run("lx1", app)
    add_run("lx2", app)
    add_run("other", other_app)
    add_run("lx3", app)

    for rid in ("lx1", "lx2", "other", "lx3"):
        r.submit(rid)

    # max_concurrent=4 也不允许两个领星任务同时跑; 非领星应用可并行
    assert started == ["lx1", "other"]
    assert store.get("lx2")["status"] == "pending"
    assert store.get("lx3")["status"] == "pending"

    # 第一个领星结束后, 下一个领星补位启动, 第三个仍等待
    r._procs.pop("lx1")
    r.pump()
    assert started == ["lx1", "other", "lx2"]
    assert store.get("lx3")["status"] == "pending"

    r._procs.pop("lx2")
    r.pump()
    assert started == ["lx1", "other", "lx2", "lx3"]


# ------------------------------------------------------------------ 业务包装层(mock 浏览器)
def test_web_task_modes_bridge_stages_without_browser(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from maxtech_backend.execution import RunContext
    from maxtech_backend.specs import AppSpec

    spec = AppSpec(
        id="lingxing_download",
        name="领星 ERP 导出",
        tagline="",
        description="",
        icon="",
        order=6,
        slots=app_mod.APP.slots,
        outputs=(),
        stages=app_mod.APP.stages,
        input_example={},
        output_example={},
        run=web_task.run,
    )
    events: list[dict[str, Any]] = []

    def make_ctx(inputs: dict[str, Any]) -> RunContext:
        return RunContext(
            run_id="t1",
            app=spec,
            output_dir=tmp_path,
            inputs=inputs,
            inputs_origin={},
            options={},
            emit=lambda ev: events.append(ev),
        )

    manifest = tmp_path / "tasks_mock.json"
    manifest.write_text("[]", encoding="utf-8")

    def fake_batch_run(**kwargs: Any) -> int:
        kwargs["on_stage"]("launch", "启动")
        kwargs["on_stage"]("snapshot", "快照")
        kwargs["on_stage"]("submit", "提交")
        kwargs["on_manifest"](manifest)
        return 0

    monkeypatch.setattr(lx_runner, "run", fake_batch_run)
    monkeypatch.setattr(
        export_center,
        "read_manifest",
        lambda _p: (
            [{"任务": "a", "编号": "123", "状态": "已提交"}],
            {},
            None,
            None,
        ),
    )

    # 1) 只建任务: 跳过 generate/download, 落清单, 不真开浏览器
    web_task.run(make_ctx({"jobs": web_task.JOB_SALES_WEEK, "mode": web_task.MODE_SUBMIT}))
    stages_emitted = {e["stage_id"]: e["status"] for e in events if e["type"] == "stage"}
    assert stages_emitted["generate"] == "skipped"
    assert stages_emitted["download"] == "skipped"

    # 2) 按清单下载: 用 mock 的 browser_ctx / page 验证不会起真浏览器
    events.clear()
    fake_page = object()
    fake_ctx = type("_BC", (), {"close": lambda self: None})()

    class _PW:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    monkeypatch.setattr(web_task, "sync_playwright", lambda: _PW())
    monkeypatch.setattr(
        browser,
        "open_logged_in",
        lambda *_a, **_k: (fake_ctx, fake_page, tmp_path),
    )

    # 下载完成后写出新文件, 由 web_task 负责登记产物
    def fake_download_writes(_page: Any, _m: Any, out: Path, **_k: Any):
        f = out / "报告下载.xlsx"
        f.write_bytes(b"xlsx")
        return ([{"任务": "a", "编号": "123", "状态": "已下载", "文件": str(f)}], manifest)

    monkeypatch.setattr(export_center, "download_from_manifest", fake_download_writes)
    web_task.run(make_ctx({"mode": web_task.MODE_DOWNLOAD, "manifest": str(manifest)}))
    stages_dl = {e["stage_id"]: e["status"] for e in events if e["type"] == "stage"}
    assert stages_dl["submit"] == "skipped"
    assert stages_dl["download"] == "done"
    assert any(e["type"] == "artifact" for e in events)


def test_preflight_uses_new_utils_import() -> None:
    result = web_task.preflight({"jobs": "运营表", "sites": "US"})
    assert result["ok"] is True
    assert result["checks"][0]["slot_id"] == "jobs"
