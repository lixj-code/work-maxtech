"""路由层共享的进程级运行时。"""

from __future__ import annotations

import asyncio

from maxtech_backend.runtime import Runtime, build_runtime

_runtime: Runtime | None = None


def get_runtime() -> Runtime:
    global _runtime
    if _runtime is None:
        _runtime = build_runtime()
    try:
        _runtime.bind_loop(asyncio.get_running_loop())
    except RuntimeError:
        pass
    return _runtime


def set_runtime(runtime: Runtime) -> None:
    global _runtime
    _runtime = runtime


def reset_runtime() -> None:
    global _runtime
    _runtime = None
