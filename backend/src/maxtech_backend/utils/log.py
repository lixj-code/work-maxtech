"""业务层日志: 统一出口, 保留 stdout/stderr 分级。

为什么自己建 logger 而不用 ``basicConfig``:
- 本机网站有两个进程。worker 子进程用 ``_LogPipe`` 把 stdout→info、stderr→warn
  转成网页日志, 所以两条流必须保持分开, 不能合并;
- worker 是**先 import 工具模块、再替换** ``sys.stdout/stderr`` 的(见
  ``web/worker.py``: 先 ``get_app()`` 后换流), 因此 handler 必须在 emit 时取流,
  构造时绑定的 handler 会写进旧流, 前端就一条日志都看不到。

环境变量:
- ``SOMNIA_LOG_LEVEL``  DEBUG / INFO / WARNING / ERROR, 默认 INFO
- ``SOMNIA_LOG_TIME``   设为 1 时每行加 ``HH:MM:SS`` 前缀
  (网站前端日志面板自带 ts 列, 默认不加, 避免时间戳重复)
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

NAME = "somnia"
TIME_FORMAT = "%H:%M:%S"
TRUE_VALUES = ("1", "true", "yes", "on")


class _LateStreamHandler(logging.StreamHandler):
    """emit 时才去取 ``sys.stdout`` / ``sys.stderr``。

    worker 子进程会把自己的流换成 ``_LogPipe``, 构造时绑定的 handler 会一直写
    原始流; 这里让 ``stream`` 每次读取当前 ``sys`` 上的对象, 换流后自动跟随。
    """

    def __init__(self, which: str) -> None:
        self._which = which
        super().__init__()  # 父类默认 stderr, 实际由下面的 property 决定

    @property
    def stream(self) -> Any:
        return getattr(sys, self._which)

    @stream.setter
    def stream(self, value: Any) -> None:
        # 父类 __init__ 会给 stream 赋值, 这里忽略, 统一用 property 动态取
        return


def _formatter() -> logging.Formatter:
    if os.environ.get("SOMNIA_LOG_TIME", "").strip().lower() in TRUE_VALUES:
        return logging.Formatter("%(asctime)s %(message)s", TIME_FORMAT)
    return logging.Formatter("%(message)s")


def _build() -> logging.Logger:
    logger = logging.getLogger(NAME)
    if logger.handlers:  # 重复 import / reload 时不要叠加 handler
        return logger
    logger.setLevel((os.environ.get("SOMNIA_LOG_LEVEL") or "INFO").strip().upper())
    logger.propagate = False  # 不惊动 root / uvicorn 的 handler

    formatter = _formatter()
    normal = _LateStreamHandler("stdout")
    normal.setFormatter(formatter)
    # 用 filter 而不是 handler level: level 只能表达 ">=", 表达不了 "小于 WARNING"
    normal.addFilter(lambda record: record.levelno < logging.WARNING)

    problem = _LateStreamHandler("stderr")
    problem.setLevel(logging.WARNING)
    problem.setFormatter(formatter)

    logger.addHandler(normal)
    logger.addHandler(problem)
    return logger


logger = _build()


def set_level(level: str | int) -> None:
    """运行期调整级别(CLI 的 ``--quiet`` 用)。"""
    logger.setLevel(level)


def debug(message: str = "") -> None:
    logger.debug(message)


def info(message: str = "") -> None:
    logger.info(message)


def warn(message: str) -> None:
    logger.warning(message)


def error(message: str) -> None:
    logger.error(message)
