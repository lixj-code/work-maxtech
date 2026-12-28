"""应用文档接口: ``GET /api/docs/{app_id}``。

读取仓库根目录 ``docs/tools/<id>.md``(兼容 ``backend/docs/tools``),
返回 ``{id, markdown}``; 未知应用或文档不存在返回 404 统一错误体。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter

from maxtech_backend import registry
from maxtech_backend.errors import ApiError

router = APIRouter()

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_REPO_ROOT = Path(__file__).resolve().parents[4]
_DOC_DIRS = (_REPO_ROOT / "docs" / "tools", _BACKEND_ROOT / "docs" / "tools")


def _find_doc(app_id: str) -> Path | None:
    # app_id 先过 registry.get_app, 只允许已注册的应用 id, 防目录穿越
    for directory in _DOC_DIRS:
        base = directory.resolve()
        doc = (base / f"{app_id}.md").resolve()
        if doc.parent == base and doc.is_file():
            return doc
    return None


@router.get("/docs/{app_id}")
def get_doc(app_id: str) -> dict[str, str]:
    try:
        registry.get_app(app_id)
    except KeyError:
        raise ApiError("E_APP_NOT_FOUND", f"未知应用: {app_id}", app_id) from None
    doc = _find_doc(app_id)
    if doc is None:
        raise ApiError("E_NOT_FOUND", f"应用 {app_id} 暂无文档", app_id, status=404)
    return {"id": app_id, "markdown": doc.read_text(encoding="utf-8")}
