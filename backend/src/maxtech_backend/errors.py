"""统一错误体(契约 v1 §4.3)。

所有业务异常都带 ``code``, HTTP 层按 ``CODE_STATUS`` 映射状态码并输出::

    {"error": {"code": "...", "message": "...", "detail": null, "run_id": null}}
"""

from __future__ import annotations

from typing import Any

# 错误码 → HTTP 状态码; 未列出的统一按 400 处理
CODE_STATUS: dict[str, int] = {
    "E_BAD_CLIENT": 400,
    "E_APP_NOT_FOUND": 404,
    "E_FS_DENIED": 403,
    "E_SLOT_MISSING": 400,
    "E_PATH_NOT_FOUND": 400,
    "E_UNSUPPORTED_FORMAT": 400,
    "E_INVALID_BODY": 400,
    "E_UPLOAD_NOT_FOUND": 400,
    "E_OUTPUT_ROOT": 400,
    "E_NOT_FOUND": 400,
    "E_UPLOAD_TOO_LARGE": 413,
    "E_RUN_NOT_FOUND": 404,
    "E_ARTIFACT_NOT_FOUND": 404,
    "E_RUN_NOT_ACTIVE": 409,
    "E_FILE_GONE": 409,
    "E_NOT_OPENABLE": 409,
    "E_UPLOAD_IN_USE": 409,
    "E_INTERNAL": 500,
}


class ApiError(Exception):
    """带错误码的业务异常; 路由层统一转成 ``{"error": {...}}``。"""

    def __init__(
        self,
        code: str,
        message: str,
        detail: Any = None,
        *,
        run_id: str | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail = detail
        self.run_id = run_id
        self.status = status

    @property
    def http_status(self) -> int:
        return self.status or CODE_STATUS.get(self.code, 400)


class InputError(ApiError):
    """输入解析/校验失败(兼容老实现的构造签名)。"""


def error_body(
    code: str,
    message: str,
    detail: Any = None,
    *,
    run_id: str | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "detail": detail,
            "run_id": run_id,
        }
    }
