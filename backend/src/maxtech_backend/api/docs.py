"""应用文档接口: ``GET /api/docs/{app_id}`` 读 ``docs/tools/<id>.md``。"""

from __future__ import annotations

from fastapi import APIRouter

from maxtech_backend.errors import ApiError

router = APIRouter()


def _docs_dir():
    # backend/src/maxtech_backend/api/docs.py -> 仓库根目录/docs/tools
    from pathlib import Path

    repo_root = Path(__file__).resolve().parents[4]
    return repo_root / "docs" / "tools"


@router.get("/docs/{app_id}")
def get_doc(app_id: str) -> dict[str, str]:
    # 防路径穿越：只接受纯文件名 id
    if not app_id or "/" in app_id or "\\" in app_id or ".." in app_id:
        raise ApiError("E_APP_NOT_FOUND", f"未知应用: {app_id}", app_id)
    path = _docs_dir() / f"{app_id}.md"
    if not path.is_file():
        raise ApiError("E_APP_NOT_FOUND", f"文档不存在: {app_id}", app_id)
    return {"id": app_id, "markdown": path.read_text(encoding="utf-8")}
