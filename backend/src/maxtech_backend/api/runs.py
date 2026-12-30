"""任务创建、查询、取消与产物目录打开。"""

from __future__ import annotations

import json
import os
import threading
import uuid
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import Annotated, Any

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

# 串行动作(如领星「下载」按钮)的 check-then-act 原子锁: 防止并发请求各建一个下载 run
_ACTION_LOCK = threading.Lock()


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


def _norm_path(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return os.path.normcase(os.path.normpath(text))


def _manifest_keys(manifest: Any) -> set[str]:
    """清单的匹配键: 归一化路径 + 根清单文件名(优先读清单里的「根清单」)。"""
    text = str(manifest or "").strip()
    if not text:
        return set()
    keys = {f"manifest:{_norm_path(text)}"}
    root = Path(text).name
    try:
        raw = json.loads(Path(text).read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("根清单"):
            root = Path(str(raw["根清单"])).name
    except (OSError, ValueError):
        pass
    if root:
        keys.add(f"root:{root.lower()}")
    return keys


def _download_keys(output_dir: Any, manifest: Any) -> set[str]:
    keys: set[str] = set()
    out = _norm_path(output_dir)
    if out:
        keys.add(f"dir:{out}")
    keys.update(_manifest_keys(manifest))
    return keys


def _active_download_keys(store: Any) -> set[str]:
    """所有 pending/running 的领星「按清单下载」任务占用的输出目录/清单键集合。"""
    from lingxing_download import web_task

    keys: set[str] = set()
    _total, active = store.list(status=["pending", "running"], app_id="lingxing_download", limit=50)
    for item in active:
        detail = store.get(item["run_id"]) or item
        inputs = detail.get("inputs") or {}
        if inputs.get("mode") != web_task.MODE_DOWNLOAD:
            continue
        keys.update(_download_keys(detail.get("output_dir"), inputs.get("manifest")))
    return keys


def _has_active_download(run: dict[str, Any]) -> bool:
    """同一输出目录/同一清单(含根清单)是否已有 pending/running 的按清单下载任务。"""
    keys = _download_keys(run.get("output_dir"), (run.get("inputs") or {}).get("manifest"))
    if not keys:
        return False
    return bool(keys & _active_download_keys(get_runtime().store))


def run_actions_for(
    run: dict[str, Any],
    *,
    hide_busy: bool = False,
    active_download_keys: set[str] | None = None,
) -> list[dict[str, Any]]:
    """这条任务现在能点哪些按钮: 由应用声明的 RunActionSpec 判断(算不出来就不出现)。

    hide_busy=True(列表页与单任务详情统一使用)会额外屏蔽「同输出目录/同清单已有排队或
    运行中按清单下载任务」的按钮, 防止连点排队重复下载; 批量场景(列表页)传入预先查好的
    active_download_keys, 避免每条 run 重复扫描活跃任务。
    """
    app = registry.all_apps().get(str(run.get("app_id") or ""))
    if app is None:
        return []
    actions = [action.to_dict() for action in app.run_actions if action.inputs_for(run) is not None]
    if not hide_busy or not actions or app.id != "lingxing_download":
        return actions
    keys = active_download_keys
    if keys is None:
        keys = _active_download_keys(get_runtime().store)
    run_keys = _download_keys(run.get("output_dir"), (run.get("inputs") or {}).get("manifest"))
    if run_keys & keys:
        return []
    return actions


@router.post("/apps/{app_id}/preview")
def preview_app(app_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """选项变化的轻量预览(领星: 勾中的分组会下哪些文件)。不建任务、不开浏览器、不碰网络。"""
    app = _require_app(app_id)
    if app.preview is None:
        return {"groups": []}
    payload = payload or {}
    raw_inputs = _dict_field(payload, "inputs")
    runtime = get_runtime()
    resolved, _origin, _raw = inputs_mod.resolve_inputs(
        app,
        raw_inputs,
        workspace_root=config_mod.workspace_root(runtime.config.workspace),
    )
    try:
        return app.preview(resolved, shared_dirs=tuple(runtime.config.shared_dirs))
    except (ValueError, KeyError) as exc:
        raise ApiError("E_INVALID_BODY", f"预览参数无效: {exc}") from exc


def _submit_run(app, raw_inputs: dict[str, Any], output_dir: Path | None = None) -> dict[str, Any]:
    runtime = get_runtime()
    workspace = config_mod.workspace_root(runtime.config.workspace)
    resolved, origin, _ = inputs_mod.resolve_inputs(app, raw_inputs, workspace_root=workspace)
    if output_dir is None:
        output_dir = config_mod.workspace_output_dir(workspace, app.output_label)
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ApiError("E_OUTPUT_ROOT", f"输出目录不可写: {exc}") from exc

    resolved, staging = relocate_uploads(raw_inputs, resolved, output_dir)
    input_mode = "upload" if staging or "upload" in origin.values() else "path"
    options = {
        "shared_dirs": list(runtime.config.shared_dirs),
        "workspace_root": str(workspace),
        "input_folder": app.input_folder,
    }
    run_id = uuid.uuid4().hex[:8]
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
    runtime.store.cleanup_expired()
    runtime.store.prune()
    runtime.runner.submit(run_id)
    return runtime.store.get(run_id) or run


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
        result = dict(app.preflight(resolved, shared_dirs=tuple(runtime.config.shared_dirs)))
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
    resolved, origin, _ = inputs_mod.resolve_inputs(app, raw_inputs, workspace_root=workspace)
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
    from lingxing_download import web_task

    direct_download = (
        app.id == "lingxing_download"
        and str(raw_inputs.get("mode") or "") == web_task.MODE_DOWNLOAD
    )
    with _ACTION_LOCK if direct_download else nullcontext():
        if direct_download:
            keys = _download_keys(output_dir, raw_inputs.get("manifest"))
            if keys & _active_download_keys(runtime.store):
                raise ApiError(
                    "E_ACTION_UNAVAILABLE",
                    "同一清单已有排队或运行中的下载任务",
                    status=409,
                )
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
        runtime.store.cleanup_expired()
        runtime.store.prune()
        runtime.runner.submit(run_id)
    return JSONResponse(jsonable_encoder(runtime.store.get(run_id) or run), status_code=201)


@router.get("/runs")
def list_runs(
    status: str | None = Query(None),
    app_id: str | None = Query(None),
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ApiError("E_INVALID_BODY", "date_from 不能晚于 date_to")
    statuses = [item.strip() for item in status.split(",") if item.strip()] if status else None
    store = get_runtime().store
    store.cleanup_expired_throttled()
    total, runs = store.list(
        status=statuses,
        app_id=app_id,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        offset=offset,
    )
    active_keys = _active_download_keys(store)
    for item in runs:
        detail = store.get(item["run_id"]) or item
        item["actions"] = run_actions_for(detail, hide_busy=True, active_download_keys=active_keys)
    return {"runs": runs, "total": total, "limit": limit, "offset": offset}


@router.post("/runs/clear")
def clear_runs() -> dict[str, Any]:
    return get_runtime().store.clear()


@router.get("/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    run = get_runtime().store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    run["actions"] = run_actions_for(run, hide_busy=True)
    return run


@router.post("/runs/{run_id}/actions/{action_id}")
def run_action(run_id: str, action_id: str) -> JSONResponse:
    """任务卡片次要按钮: 用已结束任务当输入, 在同一输出目录起一个新 run。"""
    runtime = get_runtime()
    run = runtime.store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    app = _require_app(run["app_id"])
    action = next((item for item in app.run_actions if item.id == action_id), None)
    if action is None:
        raise ApiError("E_ACTION_NOT_FOUND", "这个任务没有这个操作", action_id, run_id=run_id)
    with _ACTION_LOCK:
        inputs = action.inputs_for(run)
        if (
            inputs
            and action_id == "download"
            and app.id == "lingxing_download"
            and _has_active_download(run)
        ):
            inputs = None
        if not inputs:
            raise ApiError(
                "E_ACTION_UNAVAILABLE",
                "这条任务现在不能执行该操作(任务没跑完, 或没有可用的清单)",
                run_id=run_id,
                status=409,
            )
        created = _submit_run(app, inputs, output_dir=Path(run["output_dir"]))
    created["actions"] = run_actions_for(created)
    return JSONResponse(jsonable_encoder(created), status_code=201)


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str) -> dict[str, Any]:
    runtime = get_runtime()
    run = runtime.store.get(run_id)
    if run is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    if run["status"] not in ("pending", "running"):
        raise ApiError("E_RUN_NOT_ACTIVE", "任务已经结束,不能取消", run_id, run_id=run_id)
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
