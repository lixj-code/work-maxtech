"""产物文件打开与定位。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from maxtech_backend import config as config_mod
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError

router = APIRouter()


def _open_artifact(artifact_id: str, *, select: bool) -> dict[str, Any]:
    found = get_runtime().store.find_artifact(artifact_id)
    if found is None:
        raise ApiError("E_ARTIFACT_NOT_FOUND", "找不到这个产物", artifact_id)
    run, artifact = found
    run_id = str(run.get("run_id") or artifact.get("run_id") or "") or None
    raw_path = str(artifact.get("path") or "").strip()
    if not raw_path:
        raise ApiError("E_FILE_GONE", "产物没有可打开的文件路径", artifact_id, run_id=run_id)
    try:
        target = Path(raw_path).resolve(strict=True)
    except OSError as exc:
        raise ApiError(
            "E_FILE_GONE", "产物文件已被移动或删除", raw_path, run_id=run_id
        ) from exc
    if not target.is_file():
        raise ApiError("E_FILE_GONE", "产物文件已被移动或删除", raw_path, run_id=run_id)
    output_dir = run.get("output_dir")
    if output_dir:
        try:
            inside = target.is_relative_to(Path(str(output_dir)).resolve())
        except OSError:
            inside = False
        if not inside:
            raise ApiError(
                "E_NOT_OPENABLE",
                "产物路径不在任务输出目录内, 拒绝打开",
                raw_path,
                run_id=run_id,
            )
    try:
        config_mod.open_in_explorer(target, select=select)
    except OSError as exc:
        raise ApiError(
            "E_NOT_OPENABLE", f"无法自动打开,请手动访问: {target}", str(target), run_id=run_id
        ) from exc
    return {"ok": True, "path": str(target)}


@router.post("/artifacts/{artifact_id}/open")
def open_artifact(artifact_id: str) -> dict[str, Any]:
    """用系统默认程序打开产物文件。"""
    return _open_artifact(artifact_id, select=False)


@router.post("/artifacts/{artifact_id}/reveal")
def reveal_artifact(artifact_id: str) -> dict[str, Any]:
    """在资源管理器中定位产物文件。"""
    return _open_artifact(artifact_id, select=True)
