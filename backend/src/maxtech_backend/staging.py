"""上传暂存的磁盘逻辑: 相对路径净化、暂存目录搬到产物目录。

纯文件操作, 不碰 HTTP; 路由层只负责解析请求与拼响应。
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod


def safe_relative(relative: str, fallback: str) -> str:
    """保留子目录但不允许越界(../)。"""
    if not relative:
        return fallback
    parts = [
        part for part in Path(relative.replace("\\", "/")).parts if part not in ("", ".", "..")
    ]
    if not parts:
        return fallback
    if ":" in parts[0]:
        parts = parts[1:]
    return str(Path(*parts)) if parts else fallback


def relocate_uploads(
    raw_inputs: dict[str, Any], resolved: dict[str, Any], output_dir: Path
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """把上传暂存目录 move 到 ``<output_dir>/input``, 并改写解析结果。"""
    upload_ids: list[str] = []

    def scan(value: Any) -> None:
        if isinstance(value, str) and value.startswith(inputs_mod.UPLOAD_PREFIX):
            upload_id = value[len(inputs_mod.UPLOAD_PREFIX) :]
            # 与 inputs.upload_dir 共用同一 ID 校验, 防止 ../ 穿越搬移上传目录外的文件
            if inputs_mod.UPLOAD_ID_RE.match(upload_id) and upload_id not in upload_ids:
                upload_ids.append(upload_id)
        elif isinstance(value, (list, tuple)):
            for item in value:
                scan(item)

    for value in raw_inputs.values():
        scan(value)
    if not upload_ids:
        return resolved, None

    # 必须在 move 之前读 marker, 否则搬完后 file_count 等信息就查不到了
    infos = {upload_id: inputs_mod.upload_info(upload_id) for upload_id in upload_ids}

    mapping: dict[str, str] = {}
    total_bytes = 0
    uploads_root = config_mod.UPLOADS_DIR
    for upload_id in upload_ids:
        source = uploads_root / upload_id
        if not source.is_dir():
            continue
        destination = (
            output_dir / "input" if len(upload_ids) == 1 else output_dir / "input" / upload_id
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.move(str(source), str(destination))
        except (OSError, shutil.Error):
            shutil.copytree(source, destination, dirs_exist_ok=True)
            shutil.rmtree(source, ignore_errors=True)
        mapping[str(source)] = str(destination)
        for file in destination.rglob("*"):
            if file.is_file():
                total_bytes += file.stat().st_size

    def rewrite(value: Any) -> Any:
        if isinstance(value, str):
            for old, new in mapping.items():
                if value == old or value.startswith(old + "\\") or value.startswith(old + "/"):
                    return new + value[len(old) :]
            return value
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        return value

    new_resolved = {key: rewrite(value) for key, value in resolved.items()}
    info = infos.get(upload_ids[0]) if len(upload_ids) == 1 else None
    staging = {
        "upload_id": upload_ids[0] if len(upload_ids) == 1 else None,
        "upload_ids": upload_ids,
        "dir": str(output_dir / "input"),
        "file_count": (info or {}).get("file_count"),
        "total_bytes": total_bytes,
    }
    return new_resolved, staging
