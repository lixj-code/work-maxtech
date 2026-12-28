"""任务契约 · 运行层: worker 子进程里唯一的能力面(进度/日志/中间数据/产物)。

工具只通过 ``RunContext`` 汇报, 不返回任何值; 所有方法都只在 worker 进程内调用。
本模块只依赖 ``maxtech_backend/specs.py`` 与 ``maxtech_backend.utils.excel``, 不 import 任何服务运行时模块。
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.specs import (
    MAX_LOGS,
    PROGRESS_THROTTLE_SEC,
    AppSpec,
    ArtifactKind,
    LogLevel,
    StageSpec,
)
from maxtech_backend.utils.excel import ExcelTool


class StageHandle:
    """单个阶段的进度句柄。"""

    def __init__(self, ctx: RunContext, spec: StageSpec) -> None:
        self._ctx = ctx
        self.spec = spec
        self._done_at: float | None = None
        # 已 done/skip 的阶段不能再被 ctx.stage() 顺手补一次 done, 否则「跳过」会被改回「完成」
        self._terminal = False

    def progress(
        self,
        done: int,
        total: int,
        *,
        unit: str = "file",
        detail: str | None = None,
    ) -> None:
        percent = None if not total else round(done / total * 100, 1)
        self._ctx._emit_stage(
            self.spec,
            percent_in_stage=percent,
            indeterminate=percent is None,
            detail=detail,
            items={"done": done, "total": total, "unit": unit},
            force=False,
        )

    def detail(self, text: str) -> None:
        """只更新一句话,不碰百分比(阶段内无法细分时用)。"""
        self._ctx._emit_stage(
            self.spec,
            percent_in_stage=None,
            indeterminate=True,
            detail=text,
            items=None,
            force=False,
        )

    def indeterminate(self) -> None:
        self._ctx._emit_stage(
            self.spec,
            percent_in_stage=None,
            indeterminate=True,
            detail=None,
            items=None,
            force=True,
        )

    def done(self, detail: str | None = None) -> None:
        self._done_at = time.perf_counter()
        self._terminal = True
        self._ctx._emit_stage(
            self.spec,
            percent_in_stage=100.0,
            indeterminate=False,
            detail=detail,
            items=None,
            force=True,
            status="done",
        )

    def skip(self, reason: str) -> None:
        self._done_at = time.perf_counter()
        self._terminal = True
        self._ctx.log(reason, level="warn")
        self._ctx._emit_stage(
            self.spec,
            percent_in_stage=100.0,
            indeterminate=False,
            detail=reason,
            items=None,
            force=True,
            status="skipped",
        )


class RunContext:
    """worker 内唯一的对外能力面。"""

    def __init__(
        self,
        *,
        run_id: str,
        app: AppSpec,
        output_dir: Path,
        inputs: dict[str, Any],
        inputs_origin: dict[str, str],
        options: dict[str, Any],
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self.run_id = run_id
        self.app_id = app.id
        self.output_dir = Path(output_dir)
        self.inputs = inputs
        self.inputs_origin = inputs_origin
        self.options = options
        self._emit = emit
        self._cancelled = cancelled or (lambda: False)

        self._stages: list[StageSpec] = list(app.stages)
        self._cursor = 0
        self._current: StageHandle | None = None
        self._last_progress_at = 0.0
        self._summary: dict[str, Any] = {}
        self._summary_groups: dict[str, list[dict]] = {}
        self._warnings: list[str] = []
        self._log_seq = 0
        self._logs: list[dict[str, Any]] = []

    # —— 阶段 ——
    def stage(self, stage_id: str) -> StageHandle:
        expected = self._stages[self._cursor] if self._cursor < len(self._stages) else None
        if expected is None or expected.id != stage_id:
            raise RuntimeError(
                f"阶段顺序错误: 期望 {expected.id if expected else '(已结束)'}, 实际 {stage_id}"
            )
        if self._current is not None and not self._current._terminal:
            self._current.done()
        self._cursor += 1
        handle = StageHandle(self, expected)
        self._current = handle
        self._emit_stage(
            expected,
            percent_in_stage=None,
            indeterminate=True,
            detail=None,
            items=None,
            force=True,
            status="running",
        )
        return handle

    def _emit_stage(
        self,
        spec: StageSpec,
        *,
        percent_in_stage: float | None,
        indeterminate: bool,
        detail: str | None,
        items: dict[str, Any] | None,
        force: bool,
        status: str = "running",
    ) -> None:
        now = time.perf_counter()
        if not force and now - self._last_progress_at < PROGRESS_THROTTLE_SEC:
            return
        self._last_progress_at = now
        self._emit(
            {
                "type": "stage",
                "stage_id": spec.id,
                "status": status,
                "percent_in_stage": percent_in_stage,
                "indeterminate": indeterminate,
                "detail": detail,
                "items": items,
            }
        )

    # —— 日志 ——
    def log(self, text: str, level: LogLevel = "info") -> None:
        for line in str(text).splitlines():
            line = line.rstrip()
            if not line:
                continue
            self._log_seq += 1
            entry = {"seq": self._log_seq, "level": level, "text": line}
            self._logs.append(entry)
            if len(self._logs) > MAX_LOGS:
                self._trim_logs()
            self._emit({"type": "log", **entry})

    def _trim_logs(self) -> None:
        keep: list[dict[str, Any]] = []
        overflow = len(self._logs) - MAX_LOGS
        for entry in self._logs:
            if overflow > 0 and entry["level"] == "info":
                overflow -= 1
                continue
            keep.append(entry)
        self._logs = keep or self._logs[-MAX_LOGS:]

    def warn(self, text: str) -> None:
        text = str(text).strip()
        if text and text not in self._warnings:
            self._warnings.append(text)
        self.log(text, level="warn")

    # —— 中间数据 ——
    def set_summary(self, **kv: Any) -> None:
        for key, value in kv.items():
            self._summary[key] = value
        self._emit({"type": "summary", "summary": dict(self._summary)})

    def add_summary_group(self, label: str, rows: list[dict]) -> None:
        self._summary_groups[label] = rows[:50]
        self._emit(
            {
                "type": "summary",
                "summary": dict(self._summary),
                "summary_groups": [
                    {"label": key, "rows": val} for key, val in self._summary_groups.items()
                ],
            }
        )

    # —— 产物 ——
    def write_artifact(
        self,
        sheets: Mapping[str, pd.DataFrame] | Path,
        *,
        filename: str,
        kind: ArtifactKind = "result",
        description: str = "",
    ) -> Path:
        final = self.output_dir / filename
        partial = final.with_name(final.name + ".partial")
        final.parent.mkdir(parents=True, exist_ok=True)

        sheet_meta: list[dict[str, Any]] = []
        if isinstance(sheets, Path):
            os.replace(sheets, partial)
        else:
            frames = dict(sheets)
            for name, frame in frames.items():
                sheet_meta.append(
                    {
                        "name": name,
                        "rows": int(frame.shape[0]),
                        "cols": int(frame.shape[1]),
                        "columns": [str(col) for col in frame.columns[:20]],
                    }
                )
            partial.write_bytes(ExcelTool.write(frames))

        os.replace(partial, final)  # 原子落盘: 任何时刻被 kill 都不会留下"看起来完整"的半成品
        self._emit_artifact(
            final, filename=filename, kind=kind, description=description, sheets=sheet_meta
        )
        return final

    def add_artifact(
        self, path: Path | str, *, kind: ArtifactKind = "result", description: str = ""
    ) -> Path:
        """登记一个已经落盘的文件: 不搬移、不改名, 只发产物事件。

        工具自己直接写文件的场景(如领星把 xlsx 下载到目标目录)用它。``write_artifact`` 会
        先把文件搬成 .partial 再改回, 对几十个已就位的文件既多余, 同目录同名时还会踩到自己。
        """
        target = Path(path)
        if not target.is_file():
            raise FileNotFoundError(f"产物不存在:{target}")
        self._emit_artifact(target, filename=target.name, kind=kind, description=description)
        return target

    def _emit_artifact(
        self,
        path: Path,
        *,
        filename: str,
        kind: ArtifactKind,
        description: str,
        sheets: list[dict[str, Any]] | None = None,
    ) -> None:
        self._emit(
            {
                "type": "artifact",
                "artifact_id": uuid.uuid4().hex[:8],
                "filename": filename,
                "path": str(path),
                "kind": kind,
                "description": description,
                "size_bytes": path.stat().st_size,
                "sheets": sheets or [],
                "complete": True,
            }
        )

    @property
    def cancelled(self) -> bool:
        return bool(self._cancelled())

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise Cancelled("任务已取消")

    # 供 worker 收尾时汇总
    def snapshot(self) -> dict[str, Any]:
        return {
            "summary": dict(self._summary),
            "summary_groups": [
                {"label": key, "rows": val} for key, val in self._summary_groups.items()
            ],
            "warnings": list(self._warnings),
            "logs": list(self._logs),
        }


class Cancelled(Exception):
    """工具主动中止(阶段边界检测到取消)。"""
