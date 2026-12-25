"""utils/log 的行为契约: 分级流向 + 跟随替换后的流。

第二条是重点: ``web/worker.py`` 先 ``get_app()``(import 工具, 进而 import 本模块)
再替换 ``sys.stdout/stderr``。如果 handler 在构造时绑定了流, worker 的日志会写到
已被丢弃的旧流上, 前端一条都看不到。
"""

from __future__ import annotations

import io
import sys

from maxtech_backend.utils import log


def test_info_goes_to_stdout(capsys) -> None:
    log.info("hello-info")
    out, err = capsys.readouterr()
    assert "hello-info" in out
    assert "hello-info" not in err


def test_warn_goes_to_stderr(capsys) -> None:
    log.warn("hello-warn")
    out, err = capsys.readouterr()
    assert "hello-warn" in err
    assert "hello-warn" not in out


def test_error_goes_to_stderr(capsys) -> None:
    log.error("hello-error")
    out, err = capsys.readouterr()
    assert "hello-error" in err
    assert "hello-error" not in out


def test_default_level_hides_debug(capsys) -> None:
    log.debug("hello-debug")
    out, err = capsys.readouterr()
    assert "hello-debug" not in out + err


def test_handlers_follow_replaced_streams() -> None:
    """模拟 worker: import 之后才换流, 日志必须写进新流。"""
    fake_out, fake_err = io.StringIO(), io.StringIO()
    original_out, original_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = fake_out, fake_err
    try:
        log.info("late-info")
        log.warn("late-warn")
    finally:
        sys.stdout, sys.stderr = original_out, original_err

    assert "late-info" in fake_out.getvalue()
    assert "late-warn" in fake_err.getvalue()
    assert "late-warn" not in fake_out.getvalue()


def test_log_flows_through_worker_log_pipe() -> None:
    """真实 worker 链路: ``sys.stdout`` 是 ``_LogPipe`` 时, 每行应变成一条 ctx.log。"""
    from web.worker import _LogPipe

    class _Ctx:
        def __init__(self) -> None:
            self.lines: list[tuple[str, str]] = []

        def log(self, text: str, level: str = "info") -> None:
            self.lines.append((level, text))

    ctx = _Ctx()
    original_out = sys.stdout
    sys.stdout = _LogPipe(ctx, "info")  # type: ignore[assignment]
    try:
        log.info("第一行")
        log.info("第二行")
    finally:
        sys.stdout = original_out

    assert ctx.lines == [("info", "第一行"), ("info", "第二行")]


def test_warn_flows_through_worker_log_pipe_as_warn_level() -> None:
    from web.worker import _LogPipe

    class _Ctx:
        def __init__(self) -> None:
            self.lines: list[tuple[str, str]] = []

        def log(self, text: str, level: str = "info") -> None:
            self.lines.append((level, text))

    ctx = _Ctx()
    original_err = sys.stderr
    sys.stderr = _LogPipe(ctx, "warn")  # type: ignore[assignment]
    try:
        log.warn("出问题了")
    finally:
        sys.stderr = original_err

    assert ctx.lines == [("warn", "出问题了")]


def test_extra_whitespace_is_not_injected() -> None:
    """前端日志面板按行显示, 不能在消息前后塞级别名/时间戳。"""
    fake_out = io.StringIO()
    original_out = sys.stdout
    sys.stdout = fake_out
    try:
        log.info("纯文本")
    finally:
        sys.stdout = original_out
    assert fake_out.getvalue() == "纯文本\n"
