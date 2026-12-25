"""上传暂存: 流式落盘、限额校验、删除与过期清理。"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, UploadFile

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError

router = APIRouter()
CHUNK_SIZE = 1024 * 1024


def _safe_name(name: str) -> str:
    return Path(str(name or "upload.bin")).name or "upload.bin"


def _in_use(upload_id: str) -> bool:
    runtime = get_runtime()
    ref = f"{inputs_mod.UPLOAD_PREFIX}{upload_id}"
    for status in ("pending", "running"):
        total, _ = runtime.store.list(status=[status], limit=100)
        if not total:
            continue
        for item in runtime.store._runs.values():
            if item["status"] == status and ref in str(item.get("inputs") or {}):
                return True
    return False


@router.post("/uploads")
async def upload_files(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    runtime = get_runtime()
    inputs_mod.cleanup_expired(runtime.config.upload_expire_hours)
    upload_id = inputs_mod.new_upload_id()
    target_dir = inputs_mod.upload_dir(upload_id)
    target_dir.mkdir(parents=True, exist_ok=False)
    uploads: list[dict[str, Any]] = []
    total_batch = 0
    expires = time.time() + runtime.config.upload_expire_hours * 3600
    try:
        for upload in files:
            name = _safe_name(upload.filename or "")
            target = target_dir / name
            size = 0
            with target.open("wb") as handle:
                while True:
                    chunk = await upload.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    size += len(chunk)
                    total_batch += len(chunk)
                    if size > runtime.config.upload_max_file_bytes:
                        raise ApiError(
                            "E_UPLOAD_TOO_LARGE",
                            f"单文件不能超过 {runtime.config.upload_max_file_bytes} 字节",
                            name,
                        )
                    if total_batch > runtime.config.upload_max_batch_bytes:
                        raise ApiError(
                            "E_UPLOAD_TOO_LARGE",
                            f"单批上传不能超过 {runtime.config.upload_max_batch_bytes} 字节",
                        )
                    handle.write(chunk)
            uploads.append(
                {
                    "id": upload_id,
                    "name": name,
                    "size": size,
                    "expires_at": time.strftime(
                        "%Y-%m-%dT%H:%M:%S%z", time.localtime(expires)
                    ),
                }
            )
        inputs_mod.mark_upload_ready(
            upload_id,
            {
                "file_count": len(uploads),
                "total_bytes": total_batch,
                "files": [item["name"] for item in uploads],
            },
        )
    except Exception:
        inputs_mod.cleanup_upload(upload_id)
        raise
    finally:
        for upload in files:
            await upload.close()
    return {"uploads": uploads}


@router.delete("/uploads/{upload_id}")
def delete_upload(upload_id: str) -> dict[str, Any]:
    if inputs_mod.upload_info(upload_id) is None:
        raise ApiError(
            "E_UPLOAD_NOT_FOUND", "找不到这个上传,可能已过期", upload_id, status=404
        )
    if _in_use(upload_id):
        raise ApiError("E_UPLOAD_IN_USE", "上传文件正被任务使用,不能删除", upload_id)
    inputs_mod.cleanup_upload(upload_id)
    return {"deleted": upload_id}


@router.post("/uploads/cleanup")
def cleanup_uploads() -> dict[str, Any]:
    result = inputs_mod.cleanup_expired(get_runtime().config.upload_expire_hours)
    return {"removed": result["removed"]}
