"""断线可回查的单任务 SSE 与全局合并 SSE。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from maxtech_backend.api.deps import get_runtime
from maxtech_backend.errors import ApiError
from maxtech_backend.sse import (
    LIVE_HEARTBEAT_IDLE_SEC,
    LIVE_WINDOW_SEC,
    live_merge,
    live_payload,
    sse_frame,
)

router = APIRouter()
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


@router.get("/runs/{run_id}/events")
async def run_events(run_id: str) -> StreamingResponse:
    runtime = get_runtime()
    snapshot = runtime.store.get(run_id)
    if snapshot is None:
        raise ApiError("E_RUN_NOT_FOUND", "找不到这个任务", run_id, run_id=run_id)
    queue = runtime.bus.subscribe(run_id)

    async def stream() -> AsyncIterator[str]:
        try:
            yield sse_frame("snapshot", {"run": snapshot})
            if snapshot["status"] in ("succeeded", "failed", "cancelled"):
                return
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                kind = str(event.get("type") or "progress")
                yield sse_frame(kind, event)
                if kind in ("done", "error"):
                    return
        finally:
            runtime.bus.unsubscribe(queue, run_id)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/events")
async def live_events() -> StreamingResponse:
    runtime = get_runtime()
    queue = runtime.bus.subscribe()

    async def flush(pending: dict[str, dict[str, Any]]) -> list[str]:
        frames: list[str] = []
        for run_id, merged in list(pending.items()):
            payload = live_payload(run_id, merged, runtime.store)
            pending.pop(run_id, None)
            if payload is not None:
                frames.append(sse_frame("live", payload))
        return frames

    async def stream() -> AsyncIterator[str]:
        try:
            while True:
                try:
                    first = await asyncio.wait_for(
                        queue.get(), timeout=LIVE_HEARTBEAT_IDLE_SEC
                    )
                except asyncio.TimeoutError:
                    yield ": heartbeat\n\n"
                    continue
                pending: dict[str, dict[str, Any]] = {}
                live_merge(pending, first)
                deadline = time.monotonic() + LIVE_WINDOW_SEC
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=remaining)
                    except asyncio.TimeoutError:
                        break
                    run_id = live_merge(pending, event)
                    if event.get("type") in ("done", "error") and run_id:
                        for frame in await flush({run_id: pending.pop(run_id)}):
                            yield frame
                for frame in await flush(pending):
                    yield frame
        finally:
            runtime.bus.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream", headers=SSE_HEADERS)
