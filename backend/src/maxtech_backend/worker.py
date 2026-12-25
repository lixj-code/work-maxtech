"""worker 子进程入口: 每个任务一个独立进程(GIL 隔离 + 崩溃隔离 + 可硬取消)。

设计要点:
- 工具里所有 print 经 _LogPipe 转成网页日志(stderr → warn 级),所以业务代码不用改。
- 任何异常都转成 finish 事件;进程被 kill 时父进程靠"没收到 finish"判定 E_WORKER_CRASHED。
- 半成品(.partial)在 finally 统一清理。
"""

from __future__ import annotations

import io
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from maxtech_backend.execution import Cancelled, RunContext
from maxtech_backend.specs import LogLevel


class _LogPipe(io.TextIOBase):
    """把工具写到 stdout/stderr 的内容按行转成 ctx.log。"""

    def __init__(self, ctx: RunContext, level: LogLevel) -> None:
        self._ctx = ctx
        self._level = level
        self._buffer = ""

    def write(self, text: str) -> int:
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            if line.strip():
                self._ctx.log(line, self._level)
        return len(text)

    def flush(self) -> None:
        if self._buffer.strip():
            self._ctx.log(self._buffer, self._level)
        self._buffer = ""


def _cleanup_partials(output_dir: Path) -> None:
    for path in output_dir.rglob("*.partial*"):
        try:
            path.unlink()
        except OSError:
            pass


def worker_main(
    run_id: str,
    app_id: str,
    output_dir: str,
    inputs: dict[str, Any],
    inputs_origin: dict[str, str],
    options: dict[str, Any],
    queue: Any,
    cancel_event: Any,
) -> None:
    from maxtech_backend.registry import get_app

    backend_root = Path(__file__).resolve().parents[2]
    src_root = str(backend_root / "src")
    if src_root not in sys.path:
        sys.path.insert(0, src_root)
    os.chdir(backend_root)

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    def emit(event: dict[str, Any]) -> None:
        queue.put(event)

    app = get_app(app_id)
    ctx = RunContext(
        run_id=run_id,
        app=app,
        output_dir=out_dir,
        inputs=inputs,
        inputs_origin=inputs_origin,
        options=options,
        emit=emit,
        cancelled=cancel_event.is_set,
    )

    original_out, original_err = sys.stdout, sys.stderr
    sys.stdout = _LogPipe(ctx, "info")
    sys.stderr = _LogPipe(ctx, "warn")
    status = "failed"
    error: dict[str, Any] | None = None
    try:
        app.run(ctx)
        status = "succeeded"
    except Cancelled:
        status = "cancelled"
    except (ValueError, FileNotFoundError) as exc:
        status = "failed"
        error = {"code": "E_TOOL_FAILED", "message": str(exc), "detail": None}
    except BaseException as exc:  # noqa: BLE001 - 任何异常都必须变成可读的错误卡
        status = "failed"
        error = {
            "code": "E_INTERNAL",
            "message": f"出了点意外:{exc}",
            "detail": traceback.format_exc()[:4000],
        }
    finally:
        try:
            sys.stdout.flush()  # type: ignore[attr-defined]
            sys.stderr.flush()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass
        sys.stdout, sys.stderr = original_out, original_err
        _cleanup_partials(out_dir)

        snapshot = ctx.snapshot()
        emit(
            {
                "type": "finish",
                "status": status,
                "error": error,
                "summary": snapshot["summary"],
                "summary_groups": snapshot["summary_groups"],
                "warnings": snapshot["warnings"],
            }
        )
