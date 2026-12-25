"""任务创建、查询、取消与产物目录打开。"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod
from maxtech_backend import registry
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError
from maxtech_backend.staging import relocate_uploads

router = APIRouter()


def _require_app(app_id: Any):
    try:
        return registry.get_app(str(app_id or ""))
    except KeyError:
        raise ApiError("E_APP_NOT_FOUND", f"未知应用: {app_id}", app_id) from None


def _dict_field(payload: dict[str, Any], name: str) -> dict[str, Any]:
    value = payload.get(name) or {}
    if not isinstance(value, dict):
        raise ApiError("E_INVALID_BODY", f"{name} 必须是对象")
    return value


def _count_files(resolved: dict[str, Any]) -> int:
    count = 0
    for value in resolved.values():
        if isinstance(value, list):
            count += len(value)
        elif isinstance(value, str) and Path(value).is_file():
            count += 1
    return count


@router.post("/runs/preflight")
def preflight(payload: dict[str, Any]) -> dict[str, Any]:
    runtime = get_runtime()
    app = _require_app(payload.get("app_id"))
    raw_inputs = _dict_field(payload, "inputs")
    resolved, origin, _ = inputs_mod.resolve_inputs(
        app, raw_inputs, workspace_root=config_mod.workspace_root(runtime.config.workspace)
    )
    if app.preflight is None:
        result: dict[str, Any] = {"ok": True, "checks": [], "warnings": []}
    else:
        result = dict(
            app.preflight(resolved, shared_dirs=tuple(runtime.config.shared_dirs))
        )
    estimate = dict(result.get("estimate") or {})
    if not estimate.get("file_count"):
        estimate["file_count"] = _count_files(resolved)
    result["estimate"] = estimate
    result["resolved"] = resolved
    result["input_mode"] = "upload" if "upload" in origin.values() else "path"
    return result


@router.post("/runs")
def create_run(payload: dict[str, Any]) -> JSONResponse:
    runtime = get_runtime()
    app = _require_app(payload.get("app_id"))
    raw_inputs = _dict_field(payload, "inputs")
    options = _dict_field(payload, "options")
    workspace = config_mod.workspace_root(runtime.config.workspace)
    resolved, origin, _ = inputs_mod.resolve_inputs(
        app, raw_inputs, workspace_root=workspace
    )
    run_id = uuid.uuid4().hex[:8]
    output_dir = config_mod.workspace_output_dir(workspace, app.output_label)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ApiError("E_OUTPUT_ROOT", f"输出目录不可写: {exc}") from exc

    resolved, staging = relocate_uploads(raw_inputs, resolved, output_dir)
    input_mode = "upload" if staging or "upload" in origin.values() else "path"
    options = {
        **options,
        "shared_dirs": list(runtime.config.shared_dirs),
        "workspace_root": str(workspace),
        "input_folder": app.input_folder,
    }
    run = runtime.store.create(
        run_id=run_id,
        app=app,
        inputs=raw_inputs,
        inputs_resolved=resolved,
        inputs_origin=origin,
        input_mode=input_mode,
        staging=staging,
        options=options,
        output_dir=output_dir,
    )
    runtime.store.prune()
    runtime.runner.submit(run_id)
    return JSONResponse(
        jsonable_encoder(runtime.store.get(run_id) or run), status_code=201
    )


@router.get("/runs")
def list_runs(
    status: str | None = Query(None),
    app_id: str | None = Query(None),
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    statuses = [item.strip() for item in status.split(",") if item.strip()] if status else None
    total, runs = get_runtime().store.list(
        status=statuses, app_id=app_id, limit=limit, offset=offset
    )
    return {"runs": runs, "total": total, "limit": limit, "offset": offset}


@router.post("/runs/clear")
def clear_runs() -> dict[str, Any]:
    return get_runtime().store.clear()


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    run = get_runtime().store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    return run


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    run = runtime.store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    if run["status"] not in ("pending", "running"):
        raise ApiError(
            "E_RUN_NOT_ACTIVE", "任务已经结束,不能取消", run_id, run_id=run_id
        )
    cancelled = runtime.runner.cancel(run_id)
    return {"cancelled": bool(cancelled)}


@router.post("/runs/{run_id}/open-output")
def open_output(run_id: str) -> dict[str, Any]:
    run = get_runtime().store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    path = Path(run["output_dir"])
    if not path.is_dir():
        raise ApiError("E_FILE_GONE", "输出目录已被移动或删除", str(path), run_id=run_id)
    try:
        config_mod.open_in_explorer(path)
    except OSError as exc:
        raise ApiError(
            "E_NOT_OPENABLE", f"无法自动打开,请手动访问: {path}", str(path), run_id=run_id
        ) from exc
    return {"ok": True, "path": str(path)}
