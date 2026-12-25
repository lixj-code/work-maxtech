"""FastAPI 应用入口。"""

from fastapi import FastAPI

from maxtech_backend import __version__

app = FastAPI(title="work-maxtech backend", version=__version__)


@app.get("/")
def root() -> dict[str, str]:
    """服务基本信息。"""
    return {"name": "work-maxtech backend", "version": __version__}


@app.get("/health")
def health() -> dict[str, str]:
    """健康检查。"""
    return {"status": "ok"}


def main() -> None:
    """命令行启动入口。"""
    import uvicorn

    uvicorn.run("maxtech_backend.main:app", host="127.0.0.1", port=8000, reload=True)
