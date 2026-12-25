"""SSE 帧拼装与全局 live 流的窗口合并(纯函数, 不碰请求/连接)。

保持两条硬约束:
- 帧格式 ``id / event / data`` 三段, 前端 ``EventSource`` 按此解析;
- 全局流按 150ms 绝对窗口合并, 高频日志下稳定 6~7 帧/秒。
"""

from __future__ import annotations

import json
from typing import Any

from maxtech_backend.run_view import now_iso

LIVE_WINDOW_SEC = 0.15
LIVE_HEARTBEAT_IDLE_SEC = 15.0
LIVE_WINDOW_MAX_LOGS = 80
TERMINAL_STATUSES = ("succeeded", "failed", "cancelled")


def sse_frame(event: str, data: dict[str, Any], event_id: int | None = None) -> str:
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append("data: " + json.dumps(data, ensure_ascii=False, default=str))
    return "\n".join(lines) + "\n\n"


def live_stages(run: dict[str, Any]) -> list[dict[str, Any]]:
    """卡片要显示的阶段列表(与 store 的 stages 同构)。"""
    return [
        {
            "id": stage["id"],
            "label": stage["label"],
            "weight": stage["weight"],
            "status": stage["status"],
            "detail": stage.get("detail"),
            "percent_in_stage": stage.get("percent_in_stage"),
        }
        for stage in run["stages"]
    ]


def live_merge(pending: dict[str, dict[str, Any]], event: dict[str, Any]) -> str | None:
    """把一个原始事件并进窗口累积体, 返回 run_id。纯内存操作, 不查 store。"""
    run_id = event.get("run_id")
    if not run_id:
        return None
    kind = event.get("type")
    merged = pending.get(run_id)
    if merged is None:
        merged = {"kind": kind, "logs": [], "summary": None, "progress": None}
        pending[run_id] = merged
    merged["kind"] = kind
    if event.get("progress") is not None:
        merged["progress"] = event["progress"]
    if kind == "log":
        logs = merged["logs"]
        logs.append(
            {
                "seq": event["seq"] if event.get("seq") is not None else None,
                "ts": event.get("ts") or now_iso(),
                "level": event.get("level", "info"),
                "text": str(event.get("text", ""))[:160],
            }
        )
        if len(logs) > LIVE_WINDOW_MAX_LOGS:
            del logs[: len(logs) - LIVE_WINDOW_MAX_LOGS]
    elif kind == "summary":
        merged["summary"] = dict(event.get("summary") or {})
    return run_id


def live_payload(run_id: str, merged: dict[str, Any], store: Any) -> dict[str, Any] | None:
    """窗口到期时组装一帧 live 数据。每个 run 每窗口只查一次 store。"""
    run = store.get(run_id)
    if run is None:
        return None
    logs: list[dict[str, Any]] = []
    for entry in merged["logs"]:
        item = {"ts": entry["ts"], "level": entry["level"], "text": entry["text"]}
        if entry["seq"] is not None:
            item["seq"] = entry["seq"]
        logs.append(item)
    payload: dict[str, Any] = {
        "run_id": run_id,
        "kind": merged["kind"],
        "status": run["status"],
        "queue_position": run["queue_position"],
        "started_at": run["started_at"],
        "elapsed_sec": run["elapsed_sec"],
        "progress": merged["progress"] or run["progress"],
        "stages": live_stages(run),
        "logs": logs,
        "error": run["error"],
        "finished": merged["kind"] in ("done", "error")
        and run["status"] in TERMINAL_STATUSES,
        "artifacts_count": len(run["artifacts"]),
    }
    if merged["summary"] is not None:
        payload["summary"] = merged["summary"]
    return payload
