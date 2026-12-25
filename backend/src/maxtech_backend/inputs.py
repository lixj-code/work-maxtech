"""输入解析: 把网页传来的槽位值统一变成真实绝对路径。

槽位值只有两种形态:
- 绝对路径          ``"D:\\待整理\\7"``
- 上传暂存引用      ``"upload:u_7f3a12ab9c01"``

解析后 pipeline 与工具只看到普通绝对路径, 完全不知道"上传"这回事。
"""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from maxtech_backend import config as config_mod
from maxtech_backend.errors import InputError
from maxtech_backend.specs import AppSpec, SlotSpec
from maxtech_backend.utils.files import SUPPORTED_FORMATS, glob_any

UPLOAD_PREFIX = "upload:"
UPLOAD_ID_RE = re.compile(r"^u_[0-9a-f]{12}$")
UPLOAD_MARKER = ".upload.json"


# ------------------------------------------------------------------ 上传暂存
def new_upload_id() -> str:
    return f"u_{uuid.uuid4().hex[:12]}"


def upload_dir(upload_id: str) -> Path:
    if not UPLOAD_ID_RE.match(str(upload_id or "")):
        raise InputError("E_UPLOAD_NOT_FOUND", "这次上传已失效,请重新选择文件")
    return config_mod.UPLOADS_DIR / upload_id


def mark_upload_ready(upload_id: str, meta: dict[str, Any]) -> None:
    path = upload_dir(upload_id)
    (path / UPLOAD_MARKER).write_text(
        json.dumps({**meta, "created_at": time.time()}, ensure_ascii=False),
        encoding="utf-8",
    )


def upload_info(upload_id: str) -> dict[str, Any] | None:
    try:
        path = upload_dir(upload_id)
    except InputError:
        return None
    marker = path / UPLOAD_MARKER
    if not marker.exists():
        return None
    try:
        return json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def cleanup_upload(upload_id: str) -> None:
    try:
        path = upload_dir(upload_id)
    except InputError:
        return
    shutil.rmtree(path, ignore_errors=True)


def cleanup_expired(expire_hours: int | None = None) -> dict[str, int]:
    """惰性清理: 启动时与上传前各扫一次, 不引调度器。"""
    if expire_hours is None:
        expire_hours = config_mod.load_config().upload_expire_hours
    uploads = config_mod.UPLOADS_DIR
    if not uploads.exists():
        return {"removed": 0, "bytes": 0}
    deadline = time.time() - expire_hours * 3600
    removed = 0
    freed = 0
    for child in uploads.iterdir():
        if not child.is_dir() or not UPLOAD_ID_RE.match(child.name):
            continue
        try:
            mtime = child.stat().st_mtime
        except OSError:
            continue
        if mtime > deadline:
            continue
        for file in child.rglob("*"):
            try:
                freed += file.stat().st_size
            except OSError:
                pass
        shutil.rmtree(child, ignore_errors=True)
        removed += 1
    return {"removed": removed, "bytes": freed}


def staging_stats() -> dict[str, Any]:
    cfg = config_mod.load_config()
    count = 0
    total = 0
    uploads = config_mod.UPLOADS_DIR
    if uploads.exists():
        for child in uploads.iterdir():
            if child.is_dir() and UPLOAD_ID_RE.match(child.name):
                count += 1
                for file in child.rglob("*"):
                    try:
                        total += file.stat().st_size
                    except OSError:
                        pass
    return {
        "dir": str(uploads),
        "upload_count": count,
        "total_bytes": total,
        "expire_hours": cfg.upload_expire_hours,
    }


# ------------------------------------------------------------------ 工作目录扫描
def scan_app_input(
    app: AppSpec, workspace_root: str | Path | None = None
) -> dict[str, Any]:
    """扫描工作目录下该应用的输入子目录, 按 ``data_sources`` 的 pattern 归类文件。

    只读 ``<workspace>/<app.input_folder>``, 不递归子目录; ``~$`` 临时文件与
    ``.partial`` 半成品由 :func:`glob_any` 统一跳过。目录不存在时返回
    ``exists=False`` 与空清单, 由页面提示用户配置工作目录或上传文件。
    """
    root = config_mod.workspace_root(workspace_root)
    folder = app.input_folder or ""
    directory = config_mod.workspace_input_dir(root, folder)
    try:
        exists = directory.is_dir()
    except OSError:
        exists = False

    sources: list[dict[str, Any]] = []
    files_by_name: dict[str, dict[str, Any]] = {}
    for source in app.data_sources:
        patterns = list(source.patterns)
        if exists:
            try:
                matched = glob_any(directory, patterns)
            except PermissionError as exc:
                raise InputError(
                    "E_FS_DENIED", f"没有权限读取:{directory}", str(directory)
                ) from exc
        else:
            matched = []
        names: list[str] = []
        for path in matched:
            names.append(path.name)
            item = files_by_name.get(path.name)
            if item is None:
                try:
                    stat = path.stat()
                    size_bytes = stat.st_size
                    modified_at = (
                        datetime.fromtimestamp(stat.st_mtime)
                        .astimezone()
                        .isoformat(timespec="seconds")
                    )
                except OSError:
                    size_bytes = 0
                    modified_at = None
                item = {
                    "name": path.name,
                    "path": str(path),
                    "size_bytes": size_bytes,
                    "modified_at": modified_at,
                    "sources": [],
                }
                files_by_name[path.name] = item
            if source.name not in item["sources"]:
                item["sources"].append(source.name)
        sources.append(
            {
                "name": source.name,
                "channel": source.channel,
                "patterns": patterns,
                "ready": bool(matched),
                "count": len(matched),
                "files": names,
            }
        )

    files = sorted(files_by_name.values(), key=lambda item: item["name"].lower())
    return {
        "app_id": app.id,
        "folder": folder,
        "workspace_root": str(root),
        "path": str(directory),
        "exists": exists,
        "files": files,
        "sources": sources,
        "warnings": [],
    }


# ------------------------------------------------------------------ 解析
def _resolve_scalar(value: Any) -> tuple[str, str]:
    if not isinstance(value, str) or not value.strip():
        raise InputError("E_INVALID_BODY", "输入值不能为空")
    value = value.strip().strip('"').strip("'").rstrip("\\/")

    if value.startswith(UPLOAD_PREFIX):
        upload_id = value[len(UPLOAD_PREFIX) :]
        path = upload_dir(upload_id)
        if not path.is_dir():
            raise InputError(
                "E_UPLOAD_NOT_FOUND",
                "上传的临时文件已过期,请重新选择",
                {"expired": True},
            )
        return str(path), "upload"

    path = Path(value).expanduser()
    return str(path), "path"


def _check_format(path: Path, accept: tuple[str, ...]) -> None:
    if accept and path.suffix.lower() not in {item.lower() for item in accept}:
        raise InputError(
            "E_UNSUPPORTED_FORMAT",
            f"只支持 {' / '.join(accept)} 文件,这个文件是 {path.suffix or '(无扩展名)'}",
            str(path),
        )


def resolve_inputs(
    app: AppSpec, inputs: dict[str, Any], workspace_root: str | Path | None = None
) -> tuple[dict[str, Any], dict[str, str], dict[str, str]]:
    """返回 (解析后输入, 每个槽位的来源类型, 每个槽位的原始值)。"""
    inputs = dict(inputs or {})
    _inject_workspace_default(app, inputs, workspace_root)
    resolved: dict[str, Any] = {}
    origin: dict[str, str] = {}
    raw: dict[str, str] = {}

    for slot in app.slots:
        value = inputs.get(slot.id)
        if _is_empty(value):
            if slot.required:
                raise InputError("E_SLOT_MISSING", f"请先选择「{slot.label}」", slot.id)
            if slot.kind == "switch":
                resolved[slot.id] = bool(slot.default)
            elif slot.kind == "files":
                resolved[slot.id] = []
            elif slot.default is not None:
                resolved[slot.id] = slot.default
            continue

        if slot.kind == "switch":
            resolved[slot.id] = bool(value)
            continue
        if slot.kind in ("text", "number", "select"):
            resolved[slot.id] = value
            continue

        if slot.kind == "files":
            items = value if isinstance(value, list) else [value]
            paths: list[str] = []
            for item in items:
                target, kind = _resolve_scalar(item)
                path = Path(target)
                if kind == "upload" and path.is_dir():
                    paths.extend(
                        str(p) for p in glob_any(path, tuple("*" + s for s in SUPPORTED_FORMATS))
                    )
                elif path.is_file():
                    _check_format(path, slot.accept)
                    paths.append(str(path))
                elif path.is_dir():
                    paths.extend(
                        str(p) for p in glob_any(path, tuple("*" + s for s in SUPPORTED_FORMATS))
                    )
                else:
                    raise InputError("E_PATH_NOT_FOUND", f"这个路径不存在:{path}", str(path))
            resolved[slot.id] = paths
            origin[slot.id] = (
                "upload"
                if any(
                    isinstance(item, str) and item.startswith(UPLOAD_PREFIX) for item in items
                )
                else "path"
            )
            raw[slot.id] = str(value)
            continue

        # folder / file
        target, kind = _resolve_scalar(value)
        path = Path(target)
        if not path.exists():
            raise InputError("E_PATH_NOT_FOUND", f"这个路径不存在:{path}", str(path))
        if slot.kind == "file" and path.is_dir():
            raise InputError("E_SLOT_MISSING", f"「{slot.label}」需要一个文件,不是文件夹", slot.id)
        if slot.kind == "folder" and not path.is_dir():
            raise InputError("E_SLOT_MISSING", f"「{slot.label}」需要一个文件夹", slot.id)
        if slot.kind == "file":
            _check_format(path, slot.accept)
        resolved[slot.id] = str(path)
        origin[slot.id] = kind
        raw[slot.id] = str(value)

    _check_alternatives(app, resolved)
    return resolved, origin, raw


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, tuple)):
        return len(value) == 0
    return False


def _inject_workspace_default(
    app: AppSpec, inputs: dict[str, Any], workspace_root: str | Path | None
) -> None:
    """把工作目录下的应用输入子目录填进 primary_slot(用户已填则不动)。"""
    slot_id = app.primary_slot
    if not slot_id:
        return
    slot = slot_by_id(app, slot_id)
    if slot is None or slot.kind not in ("folder", "file"):
        return
    if not _is_empty(inputs.get(slot_id)):
        return
    inputs[slot_id] = str(config_mod.workspace_input_dir(workspace_root, app.input_folder))


def _check_alternatives(app: AppSpec, resolved: dict[str, Any]) -> None:
    """二选一槽位: alternatives 里至少填一个。"""
    for slot in app.slots:
        if not slot.alternatives:
            continue
        if not _is_empty(resolved.get(slot.id)):
            continue
        if any(not _is_empty(resolved.get(other)) for other in slot.alternatives):
            continue
        raise InputError("E_SLOT_MISSING", f"请先选择「{slot.label}」", slot.id)


def primary_input_path(resolved: dict[str, Any]) -> str | None:
    """取第一个目录/文件槽位的路径, 供"打开输入目录"用。"""
    for value in resolved.values():
        if isinstance(value, str) and value:
            return value
        if isinstance(value, list) and value:
            return value[0]
    return None


def slot_by_id(app: AppSpec, slot_id: str) -> SlotSpec | None:
    return next((slot for slot in app.slots if slot.id == slot_id), None)
