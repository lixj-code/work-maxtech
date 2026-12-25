"""跨线程事件总线: runner 线程 publish, 事件循环里的 SSE / live 流消费。"""

from __future__ import annotations

import asyncio
import threading
from typing import Any


class EventBus:
    """订阅者按 run_id 分组; ``run_id=None`` 是全局订阅(收所有任务的事件)。"""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._global: set[asyncio.Queue] = set()
        self._by_run: dict[str, set[asyncio.Queue]] = {}
        self._lock = threading.Lock()

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, run_id: str | None = None) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            if run_id is None:
                self._global.add(queue)
            else:
                self._by_run.setdefault(run_id, set()).add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue, run_id: str | None = None) -> None:
        with self._lock:
            if run_id is None:
                self._global.discard(queue)
            else:
                bucket = self._by_run.get(run_id)
                if bucket is not None:
                    bucket.discard(queue)
                    if not bucket:
                        self._by_run.pop(run_id, None)

    def publish(self, run_id: str, event: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None:
            return

        def _deliver() -> None:
            with self._lock:
                targets = list(self._by_run.get(run_id, ())) + list(self._global)
            for queue in targets:
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    pass

        try:
            loop.call_soon_threadsafe(_deliver)
        except RuntimeError:
            pass
