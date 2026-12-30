"""运行记录日期筛选与 30 天保留期清理。"""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from maxtech_backend import config as config_mod
from maxtech_backend import registry
from maxtech_backend.api import deps as deps_mod
from maxtech_backend.config import Config
from maxtech_backend.event_bus import EventBus
from maxtech_backend.main import app as fastapi_app
from maxtech_backend.runtime import Runtime
from maxtech_backend.store import RUN_RETENTION_DAYS, RunStore


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """隔离的 state/runs、uploads 与工作目录。"""
    state = tmp_path / "state"
    runs_dir = state / "runs"
    uploads_dir = state / "uploads"
    workspace = tmp_path / "ws"
    workspace.mkdir(parents=True, exist_ok=True)
    uploads_dir.mkdir(parents=True, exist_ok=True)
    state.mkdir(parents=True, exist_ok=True)
    config_path = state / "config.json"
    config_path.write_text(json.dumps({"workspace": str(workspace)}), encoding="utf-8")
    monkeypatch.setattr(config_mod, "STATE_DIR", state)
    monkeypatch.setattr(config_mod, "RUNS_DIR", runs_dir)
    monkeypatch.setattr(config_mod, "UPLOADS_DIR", uploads_dir)
    monkeypatch.setattr(config_mod, "CONFIG_PATH", config_path)
    monkeypatch.delenv("WB_OUTPUTS_DIR", raising=False)
    return {
        "tmp_path": tmp_path,
        "state": state,
        "runs_dir": runs_dir,
        "uploads_dir": uploads_dir,
        "workspace": workspace,
        "outputs": workspace / "outputs",
    }


def _new_store() -> RunStore:
    return RunStore(EventBus())


def _add_run(
    store: RunStore,
    run_id: str,
    output_dir: Path,
    *,
    created_at: datetime | None = None,
    status: str | None = None,
) -> None:
    app = registry.get_app("relation_table")
    store.create(
        run_id=run_id,
        app=app,
        inputs={},
        inputs_resolved={},
        input_mode="path",
        staging=None,
        options={},
        output_dir=output_dir,
    )
    if created_at is not None:
        store.update(run_id, created_at=created_at.isoformat())
    if status is not None:
        store.update(run_id, status=status)


def _make_output_dir(env: dict[str, Any], name: str) -> Path:
    target = env["outputs"] / name
    target.mkdir(parents=True, exist_ok=True)
    (target / "result.xlsx").write_text("artifact", encoding="utf-8")
    return target


# ------------------------------------------------------------------ 日期筛选
def test_list_filters_by_created_date(env: dict[str, Any]) -> None:
    store = _new_store()
    base = env["outputs"]
    _add_run(store, "r1", base / "a", created_at=datetime(2026, 12, 1, 9, 0).astimezone())
    _add_run(store, "r2", base / "b", created_at=datetime(2026, 12, 1, 18, 30).astimezone())
    _add_run(store, "r3", base / "c", created_at=datetime(2026, 12, 2, 8, 0).astimezone())
    _add_run(store, "r4", base / "d", created_at=datetime(2026, 11, 20, 8, 0).astimezone())

    total, runs = store.list(
        date_from=date(2026, 12, 1), date_to=date(2026, 12, 1), limit=50
    )
    assert total == 2
    assert [item["run_id"] for item in runs] == ["r2", "r1"]

    total, runs = store.list(date_from=date(2026, 12, 1), limit=50)
    assert total == 3
    assert [item["run_id"] for item in runs] == ["r3", "r2", "r1"]

    total, runs = store.list(date_to=date(2026, 11, 30), limit=50)
    assert total == 1
    assert runs[0]["run_id"] == "r4"

    # 先按日期过滤再分页: total 是过滤后的总数
    total, runs = store.list(
        date_from=date(2026, 12, 1), date_to=date(2026, 12, 1), limit=1, offset=1
    )
    assert total == 2
    assert [item["run_id"] for item in runs] == ["r1"]

    total, _runs = store.list(limit=50)
    assert total == 4


def test_api_runs_date_filter(env: dict[str, Any]) -> None:
    runtime = Runtime(Config(workspace=str(env["workspace"]), max_concurrent=2))
    deps_mod.set_runtime(runtime)
    try:
        # 用相对当前时间造数据, 避免被 GET /api/runs 触发的 30 天清理当成过期记录
        day = (datetime.now().astimezone() - timedelta(days=2)).date()
        next_day = day + timedelta(days=1)
        _add_run(
            runtime.store,
            "old-day",
            _make_output_dir(env, "old-day"),
            created_at=datetime.combine(day, time(10, 0)).astimezone(),
        )
        _add_run(
            runtime.store,
            "next-day",
            _make_output_dir(env, "next-day"),
            created_at=datetime.combine(next_day, time(10, 0)).astimezone(),
        )
        client = TestClient(fastapi_app)
        response = client.get(f"/api/runs?date_from={day}&date_to={day}")
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert [item["run_id"] for item in body["runs"]] == ["old-day"]

        invalid = client.get(f"/api/runs?date_from={next_day}&date_to={day}")
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "E_INVALID_BODY"
    finally:
        deps_mod.reset_runtime()


# ------------------------------------------------------------------ 30 天保留期
def test_cleanup_expired_removes_old_records_and_outputs(env: dict[str, Any]) -> None:
    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    old_dir = _make_output_dir(env, "old-run")
    fresh_dir = _make_output_dir(env, "fresh-run")
    _add_run(
        store,
        "old",
        old_dir,
        created_at=now - timedelta(days=RUN_RETENTION_DAYS + 1),
        status="succeeded",
    )
    _add_run(store, "fresh", fresh_dir, created_at=now - timedelta(days=2), status="succeeded")

    result = store.cleanup_expired(now=now)
    assert result == {"removed": 1, "outputs_removed": 1}
    assert store.get("old") is None
    assert not (env["runs_dir"] / "old.json").exists()
    assert not old_dir.exists()
    assert store.get("fresh") is not None
    assert (env["runs_dir"] / "fresh.json").exists()
    assert fresh_dir.is_dir()


def test_cleanup_expired_keeps_active_runs(env: dict[str, Any]) -> None:
    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    active_dir = _make_output_dir(env, "active-run")
    _add_run(
        store,
        "active",
        active_dir,
        created_at=now - timedelta(days=RUN_RETENTION_DAYS + 5),
        status="running",
    )
    result = store.cleanup_expired(now=now)
    assert result["removed"] == 0
    assert store.get("active") is not None
    assert active_dir.is_dir()


def test_cleanup_expired_keeps_shared_output_dir_until_unreferenced(
    env: dict[str, Any],
) -> None:
    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    shared_dir = _make_output_dir(env, "shared-run")
    # 模拟「下载」子任务沿用父任务输出目录
    _add_run(
        store,
        "parent",
        shared_dir,
        created_at=now - timedelta(days=RUN_RETENTION_DAYS + 1),
        status="succeeded",
    )
    _add_run(store, "child", shared_dir, created_at=now - timedelta(days=3), status="succeeded")

    result = store.cleanup_expired(now=now)
    assert result["removed"] == 1
    assert result["outputs_removed"] == 0
    assert shared_dir.is_dir()

    store.update("child", created_at=(now - timedelta(days=RUN_RETENTION_DAYS + 2)).isoformat())
    result = store.cleanup_expired(now=now)
    assert result == {"removed": 1, "outputs_removed": 1}
    assert not shared_dir.exists()


def test_cleanup_expired_never_deletes_protected_dirs(env: dict[str, Any]) -> None:
    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    old_time = now - timedelta(days=RUN_RETENTION_DAYS + 1)
    workspace = env["workspace"]
    input_dir = workspace / "关系表"
    input_dir.mkdir(parents=True, exist_ok=True)
    source_file = input_dir / "源数据.xlsx"
    source_file.write_text("user source", encoding="utf-8")
    upload_file = env["uploads_dir"] / "keep.txt"
    upload_file.write_text("upload", encoding="utf-8")
    arbitrary_dir = env["tmp_path"] / "user-folder"
    arbitrary_dir.mkdir(parents=True, exist_ok=True)
    (arbitrary_dir / "data.txt").write_text("keep", encoding="utf-8")
    # 名字叫 outputs 但不是当前 outputs 根的子目录, 也不应删除
    other_outputs = env["tmp_path"] / "other" / "outputs" / "run"
    other_outputs.mkdir(parents=True, exist_ok=True)
    (other_outputs / "data.txt").write_text("keep", encoding="utf-8")

    for run_id, output_dir in (
        ("root", workspace),
        ("input", input_dir),
        ("uploads", env["uploads_dir"]),
        ("state", env["state"]),
        ("arbitrary", arbitrary_dir),
        ("other-outputs", other_outputs),
    ):
        _add_run(store, run_id, output_dir, created_at=old_time, status="succeeded")

    result = store.cleanup_expired(now=now)
    assert result["removed"] == 6
    assert result["outputs_removed"] == 0
    assert source_file.exists()
    assert upload_file.exists()
    assert (arbitrary_dir / "data.txt").exists()
    assert (other_outputs / "data.txt").exists()
    assert env["uploads_dir"].is_dir()
    assert env["state"].is_dir()


def test_cleanup_expired_retries_when_output_dir_removal_fails(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from maxtech_backend import store as store_mod

    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    old_dir = _make_output_dir(env, "locked-run")
    _add_run(
        store,
        "locked",
        old_dir,
        created_at=now - timedelta(days=RUN_RETENTION_DAYS + 1),
        status="succeeded",
    )
    real_rmtree = store_mod.shutil.rmtree
    monkeypatch.setattr(store_mod.shutil, "rmtree", lambda *_args, **_kwargs: None)

    result = store.cleanup_expired(now=now)
    assert result == {"removed": 0, "outputs_removed": 0}
    assert store.get("locked") is not None
    assert (env["runs_dir"] / "locked.json").exists()
    assert old_dir.is_dir()

    # 目录不再被占用后, 下一次清理重试成功并删掉记录
    monkeypatch.setattr(store_mod.shutil, "rmtree", real_rmtree)
    result = store.cleanup_expired(now=now)
    assert result == {"removed": 1, "outputs_removed": 1}
    assert store.get("locked") is None
    assert not (env["runs_dir"] / "locked.json").exists()
    assert not old_dir.exists()


def test_cleanup_expired_throttled_skips_within_interval(env: dict[str, Any]) -> None:
    store = _new_store()
    now = datetime(2026, 12, 30, 12, 0).astimezone()
    old_time = now - timedelta(days=RUN_RETENTION_DAYS + 1)
    _add_run(
        store, "old1", _make_output_dir(env, "old1"), created_at=old_time, status="succeeded"
    )
    assert store.cleanup_expired_throttled(now=now) == {"removed": 1, "outputs_removed": 1}

    _add_run(
        store, "old2", _make_output_dir(env, "old2"), created_at=old_time, status="succeeded"
    )
    # 同一间隔内再次查询不重复扫盘
    assert store.cleanup_expired_throttled(now=now) == {"removed": 0, "outputs_removed": 0}
    assert store.get("old2") is not None
    # 间隔过后恢复清理
    assert store.cleanup_expired_throttled(now=now, interval_sec=0) == {
        "removed": 1,
        "outputs_removed": 1,
    }
    assert store.get("old2") is None


def test_startup_cleans_expired_records_from_disk(env: dict[str, Any]) -> None:
    now = datetime.now().astimezone()
    old_dir = _make_output_dir(env, "disk-old")
    env["runs_dir"].mkdir(parents=True, exist_ok=True)
    (env["runs_dir"] / "disk-old.json").write_text(
        json.dumps(
            {
                "run_id": "disk-old",
                "app_id": "relation_table",
                "app_name": "关系表",
                "status": "succeeded",
                "created_at": (now - timedelta(days=RUN_RETENTION_DAYS + 1)).isoformat(),
                "output_dir": str(old_dir),
                "stages": [],
                "logs": [],
                "artifacts": [],
                "summary": {},
                "progress": {},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    runtime = Runtime(Config(workspace=str(env["workspace"]), max_concurrent=2))
    summary = runtime.startup()
    assert summary["expired"]["removed"] == 1
    assert summary["expired"]["outputs_removed"] == 1
    assert runtime.store.get("disk-old") is None
    assert not (env["runs_dir"] / "disk-old.json").exists()
    assert not old_dir.exists()


def test_api_list_triggers_expired_cleanup(env: dict[str, Any]) -> None:
    runtime = Runtime(Config(workspace=str(env["workspace"]), max_concurrent=2))
    deps_mod.set_runtime(runtime)
    try:
        old_dir = _make_output_dir(env, "api-old")
        _add_run(
            runtime.store,
            "api-old",
            old_dir,
            created_at=datetime.now().astimezone() - timedelta(days=RUN_RETENTION_DAYS + 1),
            status="succeeded",
        )
        client = TestClient(fastapi_app)
        response = client.get("/api/runs")
        assert response.status_code == 200
        assert response.json()["total"] == 0
        assert runtime.store.get("api-old") is None
        assert not old_dir.exists()
    finally:
        deps_mod.reset_runtime()
