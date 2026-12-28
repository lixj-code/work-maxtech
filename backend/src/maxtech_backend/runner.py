"""任务调度: 并发上限(FIFO 排队)、子进程派生、事件转发、取消与崩溃判定。"""

from __future__ import annotations

import multiprocessing as mp
import threading
import time
from queue import Empty
from typing import Any

from maxtech_backend.config import Config
from maxtech_backend.store import RunStore, now_iso
from maxtech_backend.worker import worker_main


class Runner:
    def __init__(self, store: RunStore, config: Config) -> None:
        self.store = store
        self.config = config
        self._pending: list[str] = []
        self._procs: dict[str, mp.Process] = {}
        self._queues: dict[str, Any] = {}
        self._events: dict[str, Any] = {}
        self._cancel_requested: set[str] = set()
        self._shutting_down = False
        self._lock = threading.RLock()

    # ------------------------------------------------------------ 提交
    def submit(self, run_id: str) -> None:
        with self._lock:
            self._pending.append(run_id)
            self.pump()

    def _running_count(self) -> int:
        return len(self._procs)

    def _serial_key(self, run_id: str) -> str | None:
        """同一 ERP 账号 / Chrome profile 的任务串行键; 空表示不受串行约束。

        worker 是 daemon 子进程(不能开进程池), 串行只能由父进程调度器控制:
        同一 serial_key 同时最多一个任务在 ``_procs`` 里运行。
        """
        run = self.store.raw(run_id)
        if run is None or run.get("app_id") != "lingxing_download":
            return None
        return "erp:lingxing:default"

    def pump(self) -> None:
        """并发没满就把队首拉起来;同一 ERP 账号严格串行;每轮都刷新排队位置。"""
        with self._lock:
            limit = max(1, int(self.config.max_concurrent))
            for run_id in list(self._pending):
                if self._running_count() >= limit:
                    break
                key = self._serial_key(run_id)
                if key is not None and any(
                    self._serial_key(active_id) == key for active_id in self._procs
                ):
                    continue
                self._pending.remove(run_id)
                self._start(run_id)
            self._refresh_queue_positions()

    def _refresh_queue_positions(self) -> None:
        for index, run_id in enumerate(self._pending):
            self.store.update(run_id, queue_position=index + 1)

    def _start(self, run_id: str) -> None:
        run = self.store.raw(run_id)
        if run is None:
            return
        ctx = mp.get_context("spawn")
        queue = ctx.Queue()
        cancel_event = ctx.Event()
        process = ctx.Process(
            target=worker_main,
            args=(
                run_id,
                run["app_id"],
                run["output_dir"],
                run["inputs_resolved"],
                run["inputs_origin"] if "inputs_origin" in run else {},
                run["options"],
                queue,
                cancel_event,
            ),
            daemon=True,
        )
        try:
            process.start()
        except Exception as exc:  # noqa: BLE001 - 派生失败要落成失败任务, 不能拖垮调度循环
            self._finish(
                run_id,
                {
                    "status": "failed",
                    "error": {
                        "code": "E_WORKER_CRASHED",
                        "message": f"任务进程启动失败: {exc}",
                        "detail": None,
                    },
                },
            )
            return
        self._procs[run_id] = process
        self._queues[run_id] = queue
        self._events[run_id] = cancel_event
        self.store.update(run_id, status="running", started_at=now_iso(), queue_position=None)
        threading.Thread(
            target=self._consume, args=(run_id, process, queue), daemon=True
        ).start()

    # ------------------------------------------------------------ 事件消费
    def _consume(self, run_id: str, process: mp.Process, queue: Any) -> None:
        finished = False
        while True:
            try:
                event = queue.get(timeout=0.5)
            except Empty:
                if process.is_alive():
                    continue
                try:
                    event = queue.get(timeout=1.0)
                except Empty:
                    break
            if not isinstance(event, dict):
                continue
            if event.get("type") == "finish":
                self._finish(run_id, event)
                finished = True
                continue
            try:
                self.store.apply_event(run_id, event)
            except Exception:  # noqa: BLE001 - 单条事件坏了不该拖垮整个任务
                continue

        process.join(timeout=5)
        with self._lock:
            shutting_down = self._shutting_down
            cancel_requested = run_id in self._cancel_requested
        if not finished and not shutting_down:
            if cancel_requested:
                self.store.finish(run_id, status="cancelled")
            else:
                code = process.exitcode
                self._finish(
                    run_id,
                    {
                        "status": "failed",
                        "error": {
                            "code": "E_WORKER_CRASHED",
                            "message": f"任务进程异常退出(exitcode={code}),详见日志",
                            "detail": None,
                        },
                    },
                )
        with self._lock:
            self._procs.pop(run_id, None)
            self._queues.pop(run_id, None)
            self._events.pop(run_id, None)
            self._cancel_requested.discard(run_id)
            self._pending = [item for item in self._pending if item != run_id]
            if not self._shutting_down:
                self.pump()

    def _finish(self, run_id: str, event: dict[str, Any]) -> None:
        warnings = event.get("warnings") or []
        if warnings:
            self.store.apply_event(run_id, {"type": "warnings", "warnings": warnings})
        if event.get("summary"):
            self.store.apply_event(
                run_id,
                {
                    "type": "summary",
                    "summary": event["summary"],
                    "summary_groups": event.get("summary_groups"),
                },
            )
        status = event.get("status", "failed")
        error = event.get("error")
        if error:
            error = {**error, "run_id": run_id}
        self.store.finish(run_id, status=status, error=error)

    # ------------------------------------------------------------ 取消 / 退出
    def cancel(self, run_id: str) -> bool:
        with self._lock:
            if run_id in self._pending:
                self._pending.remove(run_id)
                self.store.finish(run_id, status="cancelled")
                self._refresh_queue_positions()
                return True
            event = self._events.get(run_id)
            process = self._procs.get(run_id)
            if event is not None and process is not None:
                self._cancel_requested.add(run_id)
        if event is None or process is None:
            return False
        event.set()
        deadline = time.time() + 3
        while time.time() < deadline and process.is_alive():
            time.sleep(0.1)
        if process.is_alive():
            process.terminate()
            process.join(timeout=3)
        # 给消费线程一点时间落终态, 让取消接口返回后紧接着的查询能读到 cancelled
        deadline = time.time() + 2
        while time.time() < deadline:
            run = self.store.get(run_id)
            if run is None or run.get("status") != "running":
                break
            time.sleep(0.05)
        return True

    def has_active(self) -> bool:
        with self._lock:
            return bool(self._pending) or bool(self._procs)

    def active_count(self) -> int:
        with self._lock:
            return len(self._pending) + len(self._procs)

    def shutdown(self) -> None:
        """进程退出: 只停子进程, 不写终态; 下次启动由 mark_interrupted 统一收尾。"""
        with self._lock:
            self._shutting_down = True
            pending = list(self._pending)
            events = dict(self._events)
            procs = dict(self._procs)
            self._pending.clear()
        for run_id in pending:
            self.store.update(run_id, queue_position=None)
        for event in events.values():
            event.set()
        for process in procs.values():
            process.join(timeout=2)
            if process.is_alive():
                process.terminate()
                process.join(timeout=3)
        with self._lock:
            self._procs.clear()
            self._queues.clear()
            self._events.clear()
            self._cancel_requested.clear()

    def mark_interrupted(self) -> int:
        return self.store.mark_interrupted()
