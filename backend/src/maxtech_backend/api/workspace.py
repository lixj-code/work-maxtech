"""工作目录设置、浏览、打开与散表归位。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod
from maxtech_backend import registry
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError

router = APIRouter()


def _workspace_body(root: Path) -> dict[str, Any]:
    folders = {app.input_folder for app in registry.all_apps().values() if app.input_folder}
    return {
        "root": str(root),
        "input_dirs": [str(root / folder) for folder in sorted(folders)],
        "outputs_dir": str(config_mod.workspace_outputs_dir(root)),
        "recent_roots": list(get_runtime().config.recent_roots),
        "exists": root.is_dir(),
    }


@router.get("/apps/{app_id}/input-scan")
def scan_app_input(app_id: str) -> dict[str, Any]:
    """扫描工作目录下该应用的输入子目录, 供数据准备页直接读取本地文件。"""
    try:
        app = registry.get_app(app_id)
    except KeyError:
        raise ApiError("E_APP_NOT_FOUND", f"未知应用: {app_id}", app_id) from None
    runtime = get_runtime()
    return inputs_mod.scan_app_input(
        app,
        workspace_root=config_mod.workspace_root(runtime.config.workspace),
    )


@router.get("/workspace")
def get_workspace() -> dict[str, Any]:
    runtime = get_runtime()
    return _workspace_body(config_mod.workspace_root(runtime.config.workspace))


@router.post("/workspace")
def set_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("root") or "").strip().strip('"')
    if not text:
        raise ApiError("E_INVALID_BODY", "root 不能为空")
    root = Path(text).expanduser()
    runtime = get_runtime()
    runtime.config.workspace = str(root)
    config_mod.remember_root(runtime.config, root)
    config_mod.save_config(runtime.config)
    return _workspace_body(root)


@router.post("/workspace/open")
def open_workspace(payload: dict[str, Any]) -> dict[str, Any]:
    text = str(payload.get("path") or "").strip().strip('"')
    if not text:
        raise ApiError("E_INVALID_BODY", "path 不能为空")
    path = Path(text).expanduser()
    if not path.exists():
        raise ApiError("E_PATH_NOT_FOUND", f"这个路径不存在:{path}", str(path))
    try:
        config_mod.open_in_explorer(path)
    except OSError as exc:
        raise ApiError(
            "E_NOT_OPENABLE", f"无法自动打开,请手动访问: {path}", str(path)
        ) from exc
    return {"ok": True, "path": str(path)}


@router.post("/workspace/tidy")
def tidy_workspace() -> dict[str, Any]:
    runtime = get_runtime()
    root = config_mod.workspace_root(runtime.config.workspace)
    if not root.is_dir():
        raise ApiError("E_PATH_NOT_FOUND", f"工作目录不存在:{root}", str(root))
    moved: list[dict[str, str]] = []
    skipped: list[str] = []
    candidates = [path for path in root.iterdir() if path.is_file()]
    for app in registry.all_apps().values():
        if not app.input_folder or not app.tidy_patterns:
            continue
        for path in candidates:
            if path in [Path(item["from"]) for item in moved]:
                continue
            if not any(path.match(pattern) for pattern in app.tidy_patterns):
                continue
            destination_dir = root / app.input_folder
            destination_dir.mkdir(parents=True, exist_ok=True)
            destination = config_mod._unique_dir(destination_dir, path.name)
            if destination.exists():
                skipped.append(str(path))
                continue
            try:
                path.replace(destination)
                moved.append({"from": str(path), "to": str(destination)})
            except OSError:
                skipped.append(str(path))
    return {"moved": moved, "skipped": skipped}


@router.get("/fs/list")
def list_fs(path: str | None = Query(None)) -> dict[str, Any]:
    target = Path(path).expanduser() if path else Path.home()
    if not target.exists() or not target.is_dir():
        raise ApiError("E_PATH_NOT_FOUND", f"目录不存在:{target}", str(target))
    try:
        children = list(target.iterdir())
    except PermissionError as exc:
        raise ApiError("E_FS_DENIED", f"没有权限读取:{target}", str(target)) from exc
    accepted = {".xlsx", ".xls", ".csv", ".xlsm"}
    dirs = sorted(
        (item.name for item in children if item.is_dir() and not item.name.startswith(".")),
        key=str.lower,
    )
    files = sorted(
        (
            item.name
            for item in children
            if item.is_file()
            and not item.name.startswith((".", "~$"))
            and item.suffix.lower() in accepted
        ),
        key=str.lower,
    )
    parent = str(target.parent) if target.parent != target else None
    return {"path": str(target), "parent": parent, "dirs": dirs, "files": files}
