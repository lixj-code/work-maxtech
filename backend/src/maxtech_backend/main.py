"""FastAPI 应用入口。

接口分层:
- ``GET /``、``GET /health``: 老前端的健康检查(无 ``/api`` 前缀, Vite 代理去前缀后命中)
- ``/api/*``: 契约 v1, 前端直接调用

写操作(非 GET)一律要求 ``X-Tool-Web: 1``, 否则 403: 别的网页没法替用户点按钮。
W2 的接口(runs / preflight / uploads / artifacts / workspace 写)这一波只占位 501。
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from maxtech_backend import __version__, config, registry


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """启动时确保运行记录与上传暂存目录存在。"""
    config.ensure_state_dirs()
    yield


app = FastAPI(title="work-maxtech backend", version=__version__, lifespan=lifespan)

# 仅本机前端(Vite 5173 开发端口)可跨域; 不放开 "*"
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(127\.0\.0\.1|localhost):5173$",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def require_client_header(request: Request, call_next):
    """写操作必须带 ``X-Tool-Web: 1``。"""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if request.headers.get("x-tool-web") != "1":
            return JSONResponse(
                status_code=403,
                content={"detail": "请求来源不被接受: 缺少 X-Tool-Web 头"},
            )
    return await call_next(request)


@app.get("/")
def root() -> dict[str, str]:
    """服务基本信息。"""
    return {"name": "work-maxtech backend", "version": __version__}


@app.get("/health")
def health() -> dict[str, str]:
    """老前端的健康检查(Vite 代理 ``/api/health`` → 去掉前缀后的 ``/health``)。"""
    return {"status": "ok"}


api = APIRouter(prefix="/api")


@api.get("/health")
def api_health() -> dict[str, Any]:
    return {"status": "ok", "pid": os.getpid(), "version": __version__}


@api.get("/apps")
def api_apps() -> list[dict[str, Any]]:
    """全部应用, 按 ``(category, order)`` 排序。"""
    return [spec.to_dict() for spec in registry.all_apps().values()]


@api.get("/apps/{app_id}")
def api_app(app_id: str) -> dict[str, Any]:
    try:
        spec = registry.get_app(app_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"未知应用: {app_id}") from None
    return spec.to_dict()


@api.get("/config")
def api_config() -> dict[str, Any]:
    return config.load_config().to_dict()


def _not_implemented(feature: str) -> JSONResponse:
    return JSONResponse(
        status_code=501,
        content={"detail": f"{feature} 将在 W2 实现", "todo": f"TODO(W2): {feature}"},
    )


# —— W2 占位: 先占住路由与契约形状, 具体实现下一波 ——
@api.post("/runs")
def api_create_run() -> JSONResponse:
    # TODO(W2): 建任务、落 backend/state/runs/<run_id>/、起 worker 子进程
    return _not_implemented("POST /api/runs")


@api.post("/runs/preflight")
def api_preflight() -> JSONResponse:
    # TODO(W2): 调 AppSpec.preflight(inputs) 返回预检报告
    return _not_implemented("POST /api/runs/preflight")


@api.get("/runs")
def api_list_runs() -> JSONResponse:
    # TODO(W2): 读 backend/state/runs/ 返回任务列表
    return _not_implemented("GET /api/runs")


@api.get("/runs/{run_id}")
def api_get_run(run_id: str) -> JSONResponse:
    # TODO(W2): 返回单个任务(状态/阶段/日志/产物)
    return _not_implemented(f"GET /api/runs/{run_id}")


@api.post("/uploads")
def api_upload() -> JSONResponse:
    # TODO(W2): 收文件到 backend/state/uploads/, 校验单文件 500MB / 批次 2GB
    return _not_implemented("POST /api/uploads")


@api.get("/artifacts/{run_id}/{artifact_id}")
def api_artifact(run_id: str, artifact_id: str) -> JSONResponse:
    # TODO(W2): 下载产物(路径校验必须留在 run 目录内)
    return _not_implemented(f"GET /api/artifacts/{run_id}/{artifact_id}")


@api.post("/workspace")
def api_workspace() -> JSONResponse:
    # TODO(W2): 切换工作目录并建好各应用输入子目录与 outputs
    return _not_implemented("POST /api/workspace")


app.include_router(api)


def main() -> None:
    """命令行启动入口。"""
    import uvicorn

    uvicorn.run("maxtech_backend.main:app", host="127.0.0.1", port=8000, reload=True)
