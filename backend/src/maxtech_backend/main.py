"""FastAPI 应用入口。

接口分层:
- ``GET /``、``GET /health``: 老前端的健康检查(无 ``/api`` 前缀, Vite 代理去前缀后命中)
- ``/api/*``: 契约 v1, 前端直接调用

写操作(非 GET/HEAD/OPTIONS)一律要求 ``X-Tool-Web: 1``, 否则 400 ``E_BAD_CLIENT``。
"""

from __future__ import annotations

import os
import time
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from maxtech_backend import __version__, config, registry
from maxtech_backend.api import artifacts as artifacts_api
from maxtech_backend.api import docs as docs_api
from maxtech_backend.api import events as events_api
from maxtech_backend.api import runs as runs_api
from maxtech_backend.api import uploads as uploads_api
from maxtech_backend.api import workspace as workspace_api
from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError, error_body

_STARTED_AT = datetime.now().astimezone()
_STARTED_MONO = time.monotonic()
_PORT = int(os.environ.get("WB_PORT", "8000"))


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动时恢复运行记录、标记中断任务并清理过期上传。"""
    get_runtime().startup()
    try:
        yield
    finally:
        get_runtime().shutdown()


app = FastAPI(title="work-maxtech backend", version=__version__, lifespan=lifespan)

# 仅本机前端(Vite 5173 开发端口)可跨域; 不放开 "*"
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):5173$",
    allow_methods=["*"],
    allow_headers=["*"],
)


# 仅本机访问; 同时拦截 DNS rebinding(伪造 Host 绕过 CORS 白名单)
# testserver 是 Starlette TestClient 默认 Host, 供 pytest 使用
_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "testserver"})


def _host_allowed(host: str) -> bool:
    """校验 Host 头: 只放行本机主机名(可带端口)。"""
    try:
        parsed = urlsplit(f"//{host}")
        hostname = parsed.hostname
        # parsed.port 会校验端口合法性, 非法端口抛 ValueError
        if parsed.port is not None and not (0 <= parsed.port <= 65535):
            return False
    except ValueError:
        return False
    if not hostname:
        return False
    allowed = set(_ALLOWED_HOSTS)
    allowed.update(
        item.strip().lower()
        for item in os.environ.get("WB_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    )
    return hostname.lower() in allowed


@app.middleware("http")
async def check_host(request: Request, call_next):
    """拒绝非本机 Host, 防止 DNS rebinding 调用 /api/*。"""
    if not _host_allowed(request.headers.get("host", "")):
        return JSONResponse(
            status_code=400,
            content=error_body("E_BAD_CLIENT", "请求来源不被接受: 非法 Host"),
        )
    return await call_next(request)


@app.middleware("http")
async def require_client_header(request: Request, call_next):
    """写操作必须带 ``X-Tool-Web: 1``。"""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-tool-web") != "1":
            return JSONResponse(
                status_code=400,
                content=error_body("E_BAD_CLIENT", "请求来源不被接受: 缺少 X-Tool-Web 头"),
            )
    return await call_next(request)


@app.exception_handler(ApiError)
async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.http_status,
        content=error_body(exc.code, exc.message, exc.detail, run_id=exc.run_id),
    )


@app.exception_handler(HTTPException)
async def handle_http_error(_request: Request, exc: HTTPException) -> JSONResponse:
    code = "E_NOT_FOUND" if exc.status_code == 404 else "E_INTERNAL"
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code, str(exc.detail)),
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content=error_body("E_INTERNAL", f"服务器内部错误: {exc}"),
    )


def root() -> dict[str, str]:
    """服务基本信息。"""
    return {"name": "work-maxtech backend", "version": __version__}


def health() -> dict[str, str]:
    """老前端的健康检查(Vite 代理 ``/api/health`` → 去掉前缀后的 ``/health``)。"""
    return {"status": "ok"}


api = APIRouter(prefix="/api")


def api_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "version": __version__,
        "pid": os.getpid(),
        "port": _PORT,
        "uptime_sec": round(time.monotonic() - _STARTED_MONO, 1),
        "started_at": _STARTED_AT.isoformat(timespec="seconds"),
    }


def api_apps() -> dict[str, Any]:
    """全部应用, 按 ``(category, order)`` 排序。"""
    return {"apps": [spec.to_dict() for spec in registry.all_apps().values()]}


def api_app(app_id: str) -> dict[str, Any]:
    try:
        spec = registry.get_app(app_id)
    except KeyError:
        raise ApiError("E_APP_NOT_FOUND", f"未知应用: {app_id}", app_id) from None
    return spec.to_dict()


def api_config() -> dict[str, Any]:
    return config.load_config().to_dict()


def api_update_config(payload: dict[str, Any]) -> dict[str, Any]:
    runtime = get_runtime()
    updated = runtime.config
    if "workspace_root" in payload or "workspace" in payload:
        value = payload.get("workspace", payload.get("workspace_root"))
        text = str(value or "").strip().strip('"')
        if not text:
            raise ApiError("E_INVALID_BODY", "workspace 不能为空")
        updated.workspace = text
        config.remember_root(updated, text)
    concurrency = payload.get("max_concurrent", payload.get("concurrency"))
    if concurrency is not None:
        if isinstance(concurrency, bool):
            raise ApiError("E_INVALID_BODY", "并发数必须是 1 到 4 的整数")
        try:
            value = int(concurrency)
        except (TypeError, ValueError):
            raise ApiError("E_INVALID_BODY", "并发数必须是 1 到 4 的整数") from None
        if value < 1 or value > config.MAX_CONCURRENT_LIMIT:
            raise ApiError("E_INVALID_BODY", "并发数必须是 1 到 4 的整数")
        updated.max_concurrent = value
    config.save_config(updated)
    return updated.to_dict()


api.add_api_route("/health", api_health, methods=["GET"])
api.add_api_route("/apps", api_apps, methods=["GET"])
api.add_api_route("/apps/{app_id}", api_app, methods=["GET"])
api.add_api_route("/config", api_config, methods=["GET"])
api.add_api_route("/config", api_update_config, methods=["PATCH"])
api.include_router(docs_api.router)
api.include_router(runs_api.router)
api.include_router(events_api.router)
api.include_router(uploads_api.router)
api.include_router(workspace_api.router)
api.include_router(artifacts_api.router)
app.include_router(api)
app.add_api_route("/", root, methods=["GET"])
app.add_api_route("/health", health, methods=["GET"])


def main() -> None:
    """命令行启动入口。"""
    import uvicorn

    uvicorn.run("maxtech_backend.main:app", host="127.0.0.1", port=8000, reload=True)
