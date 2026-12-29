"""F8 领星 ERP 导出: 注册、preview 零网络、run_actions 下载闭环、同账号串行约束。

全部用 mock / tmp_path, 不启动真实浏览器、不连接领星、不碰真实账号数据。
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import threading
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
    manifest.write_text(
        json.dumps(
            {
                "任务配置": {},
                "结果": [
                    {"任务": "销量对比-周_261228", "编号": "123", "状态": "已提交", "文件": ""}
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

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


def test_download_button_follows_manifest_pending_state(tmp_path: Path) -> None:
    pending_manifest = tmp_path / "tasks_pending.json"
    pending_manifest.write_text(
        json.dumps(
            {
                "结果": [
                    {"任务": "a", "编号": "1", "状态": "已下载", "文件": "a.xlsx"},
                    {"任务": "b", "编号": "2", "状态": "未生成", "文件": ""},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    done_manifest = tmp_path / "tasks_done.json"
    done_manifest.write_text(
        json.dumps({"结果": [{"任务": "a", "编号": "1", "状态": "已下载", "文件": "a.xlsx"}]}),
        encoding="utf-8",
    )

    base: dict[str, Any] = {
        "status": "succeeded",
        "inputs": {"mode": web_task.MODE_SUBMIT, "jobs": "关系表", "sites": "US,JP"},
        "artifacts": [
            {"filename": "tasks_pending.json", "path": str(pending_manifest), "kind": "dump"}
        ],
    }
    inputs = app_mod._download_inputs(base)
    assert inputs is not None
    assert inputs["mode"] == web_task.MODE_DOWNLOAD
    assert inputs["manifest"] == str(pending_manifest)

    # 下载任务(按清单下载)只要最新清单还有未下完项, 按钮应再次出现以便续传
    dl_run = {
        **base,
        "inputs": {**base["inputs"], "mode": web_task.MODE_DOWNLOAD},
        "artifacts": [
            {"filename": "tasks_pending.json", "path": str(pending_manifest), "kind": "dump"}
        ],
    }
    assert app_mod._download_inputs(dl_run) is not None

    # 清单全部已下载 -> 不再出现按钮(不会重复重下)
    all_done = {
        **base,
        "artifacts": [{"filename": "tasks_done.json", "path": str(done_manifest), "kind": "dump"}],
    }
    assert app_mod._download_inputs(all_done) is None

    for bad in (
        {**base, "status": "running"},
        {**base, "status": "failed"},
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


def test_concurrent_download_action_only_creates_one_run(
    env: dict[str, Any], tmp_path: Path
) -> None:
    from maxtech_backend.api import runs as runs_api
    from maxtech_backend.errors import ApiError

    submit_id = _seed_submit_run(env, tmp_path, run_id="race0001")
    barrier = threading.Barrier(2)
    outcomes: list[int] = []

    def worker() -> None:
        barrier.wait()
        try:
            resp = runs_api.run_action(submit_id, "download")
            outcomes.append(resp.status_code)
        except ApiError as exc:
            outcomes.append(exc.http_status)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == [201, 409]
    assert len(env["submitted"]) == 1


def test_create_run_direct_download_mode_blocked_when_active(
    env: dict[str, Any], tmp_path: Path
) -> None:
    client: TestClient = env["client"]
    submit_id = _seed_submit_run(env, tmp_path, run_id="dirsub01")
    detail = client.get(f"/api/runs/{submit_id}").json()
    manifest_path = detail["artifacts"][0]["path"]

    first = client.post(
        "/api/runs",
        json={
            "app_id": "lingxing_download",
            "inputs": {"mode": web_task.MODE_DOWNLOAD, "manifest": manifest_path},
        },
        headers={"X-Tool-Web": "1"},
    )
    assert first.status_code == 201
    # 再直接 POST 同清单的按清单下载(即使 output_dir 不同) -> 409
    second = client.post(
        "/api/runs",
        json={
            "app_id": "lingxing_download",
            "inputs": {"mode": web_task.MODE_DOWNLOAD, "manifest": manifest_path},
        },
        headers={"X-Tool-Web": "1"},
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "E_ACTION_UNAVAILABLE"
    assert len(env["submitted"]) == 1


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
    other_app = registry.get_app("sales_comparison_jijia")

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

    monkeypatch.setattr(web_task, "PROFILE_DIR", tmp_path / "profile")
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


def _write_manifest(path: Path, results: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"任务配置": {}, "结果": results}, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def test_partial_download_offers_resume_and_hides_while_downloading(
    env: dict[str, Any], tmp_path: Path
) -> None:
    client: TestClient = env["client"]
    rt: Runtime = env["rt"]
    out_dir = tmp_path / "ws" / "outputs" / "lingxing-test"
    manifest = _write_manifest(
        out_dir / "tasks_20261228_101000.json",
        [{"任务": "a", "编号": "1", "状态": "已提交", "文件": ""}],
    )
    submit_id = _seed_submit_run(
        env,
        tmp_path,
        run_id="sub00001",
        artifacts=[
            {"artifact_id": "a1", "filename": manifest.name, "path": str(manifest), "kind": "dump"}
        ],
    )

    first = client.post(
        f"/api/runs/{submit_id}/actions/download", json={}, headers={"X-Tool-Web": "1"}
    )
    assert first.status_code == 201
    dl1_id = first.json()["run_id"]

    # 下载中(pending)时, 原卡片不再显示「下载」(详情与列表一致), 再点返回 409 防重复排队
    assert client.get(f"/api/runs/{submit_id}").json()["actions"] == []
    listed = client.get("/api/runs", params={"app_id": "lingxing_download"}).json()["runs"]
    submit_row = next(item for item in listed if item["run_id"] == submit_id)
    assert submit_row["actions"] == []
    blocked = client.post(
        f"/api/runs/{submit_id}/actions/download", json={}, headers={"X-Tool-Web": "1"}
    )
    assert blocked.status_code == 409

    # 第一次下载部分完成: 1 条已下载 + 1 条未生成, 最新清单出现「下载」按钮以便续传
    latest = _write_manifest(
        out_dir / "tasks_20261228_102000.json",
        [
            {"任务": "a", "编号": "1", "状态": "已下载", "文件": "a.xlsx"},
            {"任务": "b", "编号": "2", "状态": "未生成", "文件": ""},
        ],
    )
    rt.store.apply_event(
        dl1_id,
        {
            "type": "artifact",
            "artifact_id": "a2",
            "filename": latest.name,
            "path": str(latest),
            "kind": "dump",
        },
    )
    rt.store.finish(dl1_id, status="succeeded")
    dl_detail = client.get(f"/api/runs/{dl1_id}").json()
    assert [a["id"] for a in dl_detail["actions"]] == ["download"]

    second = client.post(
        f"/api/runs/{dl1_id}/actions/download", json={}, headers={"X-Tool-Web": "1"}
    )
    assert second.status_code == 201
    assert second.json()["inputs"]["manifest"] == str(latest)


def test_all_downloaded_manifest_hides_download_action(env: dict[str, Any], tmp_path: Path) -> None:
    client: TestClient = env["client"]
    out_dir = tmp_path / "ws" / "outputs" / "lingxing-test"
    manifest = _write_manifest(
        out_dir / "tasks_20261228_101000.json",
        [{"任务": "a", "编号": "1", "状态": "已下载", "文件": "a.xlsx"}],
    )
    run_id = _seed_submit_run(
        env,
        tmp_path,
        run_id="done0001",
        artifacts=[
            {"artifact_id": "a1", "filename": manifest.name, "path": str(manifest), "kind": "dump"}
        ],
    )
    assert client.get(f"/api/runs/{run_id}").json()["actions"] == []
    resp = client.post(f"/api/runs/{run_id}/actions/download", json={}, headers={"X-Tool-Web": "1"})
    assert resp.status_code == 409


def test_run_download_syncs_manifest_state_and_handles_partial(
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
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    monkeypatch.setattr(web_task, "PROFILE_DIR", tmp_path / "profile")

    original = _write_manifest(
        out_dir / "tasks_old.json",
        [
            {"任务": "a", "编号": "1", "状态": "已提交", "文件": ""},
            {"任务": "b", "编号": "2", "状态": "已提交", "文件": ""},
        ],
    )

    class _BC:
        def close(self) -> None:
            return None

    class _PW:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    monkeypatch.setattr(web_task, "sync_playwright", lambda: _PW())
    monkeypatch.setattr(browser, "open_logged_in", lambda *_a, **_k: (_BC(), object(), out_dir))

    merged = [
        {"任务": "a", "编号": "1", "状态": "已下载", "文件": str(out_dir / "a.xlsx")},
        {"任务": "b", "编号": "2", "状态": "未生成", "文件": ""},
    ]
    new_manifest = _write_manifest(logs_dir / "tasks_new.json", merged)

    def fake_download(_page: Any, _m: Any, out: Path, **_k: Any):
        (out / "a.xlsx").write_bytes(b"x")
        return merged, new_manifest

    monkeypatch.setattr(export_center, "download_from_manifest", fake_download)

    events: list[dict[str, Any]] = []
    ctx = RunContext(
        run_id="dl1",
        app=spec,
        output_dir=out_dir,
        inputs={"mode": web_task.MODE_DOWNLOAD, "manifest": str(original)},
        inputs_origin={},
        options={},
        emit=lambda ev: events.append(ev),
    )
    web_task.run(ctx)

    # 原清单被同步为合并后的状态(1 已下载 + 1 未生成), 再点下载不会重复下 a
    synced = json.loads(original.read_text(encoding="utf-8"))["结果"]
    assert [item["状态"] for item in synced] == ["已下载", "未生成"]
    assert any(ev["type"] == "artifact" and ev["filename"] == "tasks_new.json" for ev in events)
    assert any(ev["type"] == "log" and "还有 1 个任务未下完" in ev["text"] for ev in events)

    # 零落盘且不是全部未生成(有失败) -> 明确失败, 不误判完成
    failed_manifest = _write_manifest(
        out_dir / "tasks_fail.json",
        [
            {"任务": "a", "编号": "1", "状态": "已提交", "文件": ""},
            {"任务": "b", "编号": "2", "状态": "已提交", "文件": ""},
        ],
    )
    monkeypatch.setattr(
        export_center,
        "download_from_manifest",
        lambda *_a, **_k: (
            [
                {"任务": "a", "编号": "1", "状态": "失败", "文件": ""},
                {"任务": "b", "编号": "2", "状态": "失败", "文件": ""},
            ],
            _write_manifest(
                logs_dir / "tasks_fail_new.json",
                [
                    {"任务": "a", "编号": "1", "状态": "失败", "文件": ""},
                    {"任务": "b", "编号": "2", "状态": "失败", "文件": ""},
                ],
            ),
        ),
    )
    ctx2 = RunContext(
        run_id="dl2",
        app=spec,
        output_dir=out_dir,
        inputs={"mode": web_task.MODE_DOWNLOAD, "manifest": str(failed_manifest)},
        inputs_origin={},
        options={},
        emit=lambda _ev: None,
    )
    with pytest.raises(ValueError, match="没有下载到任何文件"):
        web_task.run(ctx2)


def test_run_download_all_downloaded_returns_success_without_browser(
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
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    monkeypatch.setattr(web_task, "PROFILE_DIR", tmp_path / "profile")
    manifest = _write_manifest(
        out_dir / "tasks_old.json",
        [{"任务": "a", "编号": "1", "状态": "已下载", "文件": "a.xlsx"}],
    )

    def _no_browser(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("清单全部已下载时不应打开浏览器")

    monkeypatch.setattr(web_task, "sync_playwright", _no_browser)
    monkeypatch.setattr(browser, "open_logged_in", _no_browser)

    events: list[dict[str, Any]] = []
    ctx = RunContext(
        run_id="dl_done",
        app=spec,
        output_dir=out_dir,
        inputs={"mode": web_task.MODE_DOWNLOAD, "manifest": str(manifest)},
        inputs_origin={},
        options={},
        emit=lambda ev: events.append(ev),
    )
    web_task.run(ctx)

    summary = ctx.snapshot()["summary"]
    assert summary["已下载"] == 1
    assert summary["落盘文件"] == 0
    stages = {e["stage_id"]: e["status"] for e in events if e["type"] == "stage"}
    assert stages["download"] == "skipped"
    assert any(e["type"] == "artifact" and e["filename"] == manifest.name for e in events)
    assert any(e["type"] == "log" and "都已经下载过" in e["text"] for e in events)
    # 清单已全部下载 -> 卡片不再出现「下载」
    assert (
        app_mod._download_inputs(
            {
                "status": "succeeded",
                "inputs": {"mode": web_task.MODE_DOWNLOAD},
                "artifacts": [{"filename": manifest.name, "path": str(manifest)}],
            }
        )
        is None
    )


def test_manifest_sync_is_path_bound_and_only_on_success(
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
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    logs_dir = tmp_path / "logs"
    logs_dir.mkdir()
    monkeypatch.setattr(web_task, "PROFILE_DIR", tmp_path / "profile")

    # 同一天重复「只建任务」: A、B 两批任务名相同但编号不同, 同在 output_dir
    manifest_a = _write_manifest(
        out_dir / "tasks_A.json",
        [
            {"任务": "a", "编号": "1", "状态": "已提交", "文件": ""},
            {"任务": "b", "编号": "2", "状态": "已提交", "文件": ""},
        ],
    )
    manifest_b = _write_manifest(
        out_dir / "tasks_B.json",
        [
            {"任务": "a", "编号": "901", "状态": "已提交", "文件": ""},
            {"任务": "b", "编号": "902", "状态": "已提交", "文件": ""},
        ],
    )

    class _BC:
        def close(self) -> None:
            return None

    class _PW:
        def __enter__(self) -> Any:
            return self

        def __exit__(self, *_a: Any) -> None:
            return None

    monkeypatch.setattr(web_task, "sync_playwright", lambda: _PW())
    monkeypatch.setattr(browser, "open_logged_in", lambda *_a, **_k: (_BC(), object(), out_dir))

    merged = [
        {"任务": "a", "编号": "1", "状态": "已下载", "文件": str(out_dir / "a.xlsx")},
        {"任务": "b", "编号": "2", "状态": "未生成", "文件": ""},
    ]
    new_manifest = _write_manifest(logs_dir / "tasks_new.json", merged)

    def fake_download(_page: Any, _m: Any, out: Path, **_k: Any):
        (out / "a.xlsx").write_bytes(b"x")
        return merged, new_manifest

    monkeypatch.setattr(export_center, "download_from_manifest", fake_download)
    ctx = RunContext(
        run_id="dlA",
        app=spec,
        output_dir=out_dir,
        inputs={"mode": web_task.MODE_DOWNLOAD, "manifest": str(manifest_a)},
        inputs_origin={},
        options={},
        emit=lambda _ev: None,
    )
    web_task.run(ctx)

    synced_a = json.loads(manifest_a.read_text(encoding="utf-8"))
    assert [item["状态"] for item in synced_a["结果"]] == ["已下载", "未生成"]
    assert synced_a["根清单"] == "tasks_A.json"
    # B 批次任务名相同但编号不同 -> 绝不能被 A 的下载覆盖
    untouched_b = json.loads(manifest_b.read_text(encoding="utf-8"))["结果"]
    assert [item["编号"] for item in untouched_b] == ["901", "902"]
    assert [item["状态"] for item in untouched_b] == ["已提交", "已提交"]

    # 失败(零落盘且有失败条目)时不写回清单
    manifest_c = _write_manifest(
        out_dir / "tasks_C.json",
        [
            {"任务": "a", "编号": "1", "状态": "已提交", "文件": ""},
            {"任务": "b", "编号": "2", "状态": "已提交", "文件": ""},
        ],
    )
    fail_merged = [
        {"任务": "a", "编号": "1", "状态": "失败", "文件": ""},
        {"任务": "b", "编号": "2", "状态": "失败", "文件": ""},
    ]
    monkeypatch.setattr(
        export_center,
        "download_from_manifest",
        lambda *_a, **_k: (
            fail_merged,
            _write_manifest(logs_dir / "tasks_c_new.json", fail_merged),
        ),
    )
    ctx_c = RunContext(
        run_id="dlC",
        app=spec,
        output_dir=out_dir,
        inputs={"mode": web_task.MODE_DOWNLOAD, "manifest": str(manifest_c)},
        inputs_origin={},
        options={},
        emit=lambda _ev: None,
    )
    with pytest.raises(ValueError, match="没有下载到任何文件"):
        web_task.run(ctx_c)
    untouched_c = json.loads(manifest_c.read_text(encoding="utf-8"))["结果"]
    assert [item["状态"] for item in untouched_c] == ["已提交", "已提交"]


def test_download_button_hidden_for_corrupt_or_empty_manifest(tmp_path: Path) -> None:
    corrupt = tmp_path / "tasks_corrupt.json"
    corrupt.write_text("{bad json", encoding="utf-8")
    empty = _write_manifest(tmp_path / "tasks_empty.json", [])
    for path in (corrupt, empty):
        run = {
            "status": "succeeded",
            "inputs": {"mode": web_task.MODE_SUBMIT},
            "artifacts": [{"filename": path.name, "path": str(path)}],
        }
        assert app_mod._download_inputs(run) is None


def test_preflight_uses_new_utils_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web_task, "PROFILE_DIR", tmp_path / "profile")
    result = web_task.preflight({"jobs": "运营表", "sites": "US"})
    assert result["ok"] is True
    assert result["checks"][0]["slot_id"] == "jobs"


def _hold_windows_lockfile(path: Path) -> int:
    """用 Windows 独占句柄打开 lockfile, 复现 Chrome/Playwright 占用 profile 的行为。"""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateFileW.restype = ctypes.c_void_p
    kernel32.CreateFileW.argtypes = [
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
    ]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel32.CreateFileW(
        str(path),
        0x80000000 | 0x40000000,  # GENERIC_READ | GENERIC_WRITE
        0,  # 不共享(Chrome 同款)
        None,
        4,  # OPEN_ALWAYS
        0x80,  # FILE_ATTRIBUTE_NORMAL
        None,
    )
    assert handle not in (None, 0, ctypes.c_void_p(-1).value)
    return handle


@pytest.mark.skipif(os.name != "nt", reason="Windows Chrome 用 lockfile 独占句柄占位")
def test_windows_lockfile_profile_occupancy_blocks_preflight_and_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    lockfile = profile / "lockfile"
    # Windows Chrome/Playwright 生成 0 字节 lockfile, 没有 SingletonLock
    lockfile.write_bytes(b"")
    monkeypatch.setattr(web_task, "PROFILE_DIR", profile)

    # 强杀残留的 lockfile 能正常打开, 不算占用
    assert web_task.profile_in_use() is False
    assert web_task.preflight({"jobs": "运营表", "sites": "US"})["ok"] is True

    handle = _hold_windows_lockfile(lockfile)
    try:
        assert web_task.profile_in_use() is True
        result = web_task.preflight({"jobs": "运营表", "sites": "US"})
        assert result["ok"] is False
        mode_check = next(c for c in result["checks"] if c["slot_id"] == "mode")
        assert mode_check["level"] == "error"
        assert mode_check["ok"] is False

        class _FakeCtx:
            inputs: dict[str, Any] = {"jobs": "运营表", "sites": "US", "mode": web_task.MODE_SUBMIT}

        with pytest.raises(ValueError, match="profile 正被占用"):
            web_task.run(_FakeCtx())
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)

    # 释放后恢复空闲
    assert web_task.profile_in_use() is False


@pytest.mark.skipif(os.name == "nt", reason="非 Windows 平台 Chrome 用 SingletonLock")
def test_posix_singleton_lock_blocks_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    profile = tmp_path / "profile"
    profile.mkdir()
    (profile / "SingletonLock").write_text("", encoding="utf-8")
    monkeypatch.setattr(web_task, "PROFILE_DIR", profile)
    assert web_task.profile_in_use() is True
    result = web_task.preflight({"jobs": "运营表", "sites": "US"})
    assert result["ok"] is False
    mode_check = next(c for c in result["checks"] if c["slot_id"] == "mode")
    assert mode_check["level"] == "error"
    assert mode_check["ok"] is False


def test_profile_and_log_dirs_default_and_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lingxing_download import config as lx_config

    default_profile, default_logs = lx_config.resolve_data_dirs({})
    assert default_profile == lx_config._STATE_ROOT / "profile"
    assert default_logs == lx_config._STATE_ROOT / "logs"
    # 空串当未设置(不能变成当前目录)
    assert lx_config.resolve_data_dirs({"LINGXING_PROFILE_DIR": "", "LINGXING_LOG_DIR": "   "}) == (
        lx_config._STATE_ROOT / "profile",
        lx_config._STATE_ROOT / "logs",
    )
    # 模块当前值与当前环境解析一致(外部设置了 LINGXING_PROFILE_DIR 也不会误判)
    assert (lx_config.PROFILE_DIR, lx_config.LOG_DIR) == lx_config.resolve_data_dirs()

    monkeypatch.setenv("LINGXING_PROFILE_DIR", str(tmp_path / "p"))
    monkeypatch.setenv("LINGXING_LOG_DIR", str(tmp_path / "l"))
    assert lx_config.resolve_data_dirs() == (tmp_path / "p", tmp_path / "l")
    # 自定义路径不触发老站 profile 复制
    assert lx_config.ensure_profile_ready(tmp_path / "p") == tmp_path / "p"
    assert not (tmp_path / "p").exists()


def test_ensure_profile_ready_copies_legacy_profile_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from lingxing_download import config as lx_config

    legacy = tmp_path / "legacy-profile"
    legacy.mkdir()
    (legacy / "Cookies").write_text("login-state", encoding="utf-8")
    (legacy / "lockfile").write_bytes(b"")
    state_root = tmp_path / "state"
    monkeypatch.setattr(lx_config, "_LEGACY_PROFILE_DIR", legacy)
    monkeypatch.setattr(lx_config, "_STATE_ROOT", state_root)

    target = state_root / "profile"
    assert lx_config.ensure_profile_ready(target) == target
    assert (target / "Cookies").read_text(encoding="utf-8") == "login-state"
    assert not (target / "lockfile").exists()  # 老站锁文件不复制

    # 目标已存在时不再覆盖(保留新站自己的登录态)
    (target / "Cookies").write_text("new-state", encoding="utf-8")
    lx_config.ensure_profile_ready(target)
    assert (target / "Cookies").read_text(encoding="utf-8") == "new-state"
