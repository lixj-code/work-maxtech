"""Run 的对外视图: 时间戳、私有字段脱敏、列表摘要。

``_stage_seq`` / ``_log_seq`` 这类下划线开头的是内部计数器, 一律不下发前端。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def public_run(run: dict[str, Any]) -> dict[str, Any]:
    """详情视图: 去掉内部计数器字段。"""
    return {k: v for k, v in run.items() if not k.startswith("_")}


def summary_run(run: dict[str, Any]) -> dict[str, Any]:
    """列表视图: 任务卡片要显示「第几步 / 正在做什么 / 最近几条日志」。"""
    return {
        "run_id": run["run_id"],
        "app_id": run["app_id"],
        "app_name": run["app_name"],
        "status": run["status"],
        "created_at": run["created_at"],
        "started_at": run["started_at"],
        "finished_at": run["finished_at"],
        "elapsed_sec": run["elapsed_sec"],
        "artifact_count": len(run["artifacts"]),
        "progress": run["progress"],
        "error": run["error"],
        "queue_position": run["queue_position"],
        "stages": [
            {
                "id": stage["id"],
                "label": stage["label"],
                "weight": stage["weight"],
                "status": stage["status"],
                "detail": stage.get("detail"),
                "percent_in_stage": stage.get("percent_in_stage"),
            }
            for stage in run["stages"]
        ],
        "recent_logs": [
            {
                "seq": entry["seq"],
                "ts": entry["ts"],
                "level": entry["level"],
                "text": entry["text"][:160],
            }
            for entry in run["logs"][-8:]
        ],
    }
