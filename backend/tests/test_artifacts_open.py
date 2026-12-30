"""产物打开/定位接口: POST /api/artifacts/{id}/open|reveal。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from maxtech_backend import config as config_mod
from maxtech_backend import registry
from maxtech_backend.api import deps as deps_mod
from maxtech_backend.config import Config
from maxtech_backend.main import app as fastapi_app
from maxtech_backend.runtime import Runtime

HEADERS = {"X-Tool-Web": "1"}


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
    runtime = Runtime(Config(workspace=str(workspace), max_concurrent=2))
    deps_mod.set_runtime(runtime)
    try:
        yield {"workspace": workspace, "outputs": workspace / "outputs", "runtime": runtime}
    finally:
        deps_mod.reset_runtime()


def _add_artifact_run(
    env: dict[str, Any],
    *,
    run_id: str = "run-1",
    artifact_id: str = "art-1",
    path: Path | None = None,
) -> Path:
    output_dir = env["outputs"] / run_id
    output_dir.mkdir(parents=True, exist_ok=True)
    target = path if path is not None else output_dir / "result.xlsx"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("artifact", encoding="utf-8")
    store = env["runtime"].store
    store.create(
        run_id=run_id,
        app=registry.get_app("relation_table"),
        inputs={},
        inputs_resolved={},
        input_mode="path",
        staging=None,
        options={},
        output_dir=output_dir,
    )
    store.apply_event(
        run_id,
        {
            "type": "artifact",
            "artifact_id": artifact_id,
            "filename": target.name,
            "path": str(target),
            "kind": "result",
            "size_bytes": target.stat().st_size,
            "description": "",
            "sheets": [],
            "complete": True,
        },
    )
    return target


def test_open_existing_artifact_calls_open_in_explorer(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _add_artifact_run(env)
    calls: list[tuple[Path, bool]] = []

    def fake_open(path: str | Path, *, select: bool = False) -> None:
        calls.append((Path(path), select))

    monkeypatch.setattr(config_mod, "open_in_explorer", fake_open)
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/open", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "path": str(target.resolve())}
    assert calls == [(target.resolve(), False)]


def test_reveal_artifact_uses_select(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _add_artifact_run(env)
    calls: list[tuple[Path, bool]] = []

    def fake_open(path: str | Path, *, select: bool = False) -> None:
        calls.append((Path(path), select))

    monkeypatch.setattr(config_mod, "open_in_explorer", fake_open)
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/reveal", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"ok": True, "path": str(target.resolve())}
    assert calls == [(target.resolve(), True)]


def test_open_missing_artifact_returns_404(env: dict[str, Any]) -> None:
    _add_artifact_run(env)
    response = TestClient(fastapi_app).post("/api/artifacts/nope/open", headers=HEADERS)
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "E_ARTIFACT_NOT_FOUND"


def test_open_deleted_file_returns_file_gone(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    target = _add_artifact_run(env)
    target.unlink()
    monkeypatch.setattr(config_mod, "open_in_explorer", lambda *a, **k: None)
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/open", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "E_FILE_GONE"


def test_open_failure_returns_not_openable(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_artifact_run(env)

    def boom(path: str | Path, *, select: bool = False) -> None:
        raise OSError("no desktop session")

    monkeypatch.setattr(config_mod, "open_in_explorer", boom)
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/open", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "E_NOT_OPENABLE"


def test_open_artifact_outside_output_dir_is_rejected(
    env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = env["workspace"] / "outside.txt"
    outside.parent.mkdir(parents=True, exist_ok=True)
    outside.write_text("x", encoding="utf-8")
    _add_artifact_run(env, path=outside)
    calls: list[Path] = []
    monkeypatch.setattr(
        config_mod, "open_in_explorer", lambda path, *, select=False: calls.append(Path(path))
    )
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/open", headers=HEADERS)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "E_NOT_OPENABLE"
    assert calls == []


def test_open_artifact_requires_tool_web_header(env: dict[str, Any]) -> None:
    _add_artifact_run(env)
    response = TestClient(fastapi_app).post("/api/artifacts/art-1/open")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "E_BAD_CLIENT"
