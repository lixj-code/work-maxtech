"""任务状态中心: 单一真相源, REST 与 SSE 都读这里。

worker 子进程通过 runner 转发事件进来, 本模块负责把事件合并进 Run 对象、
按权重算总进度, 再交给 EventBus 广播。
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from maxtech_backend import config as config_mod
from maxtech_backend.event_bus import EventBus
from maxtech_backend.run_view import now_iso, public_run, summary_run
from maxtech_backend.specs import MAX_LOGS, AppSpec

KEEP_RUNS = 50
SAVE_THROTTLE_SEC = 1.0

__all__ = ["EventBus", "RunStore", "now_iso"]


def _runs_dir() -> Path:
    return config_mod.RUNS_DIR


class RunStore:
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._runs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._last_save: dict[str, float] = {}

    # ---------------------------------------------------------- 创建
    def create(
        self,
        *,
        run_id: str,
        app: AppSpec,
        inputs: dict[str, Any],
        inputs_resolved: dict[str, Any],
        input_mode: str,
        staging: dict[str, Any] | None,
        options: dict[str, Any],
        output_dir: Path,
        inputs_origin: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        stages = [
            {
                "id": stage.id,
                "label": stage.label,
                "weight": stage.weight,
                "status": "pending",
                "percent_in_stage": None,
                "indeterminate": True,
                "detail": None,
                "items": None,
                "started_at": None,
                "finished_at": None,
            }
            for stage in app.stages
        ]
        run: dict[str, Any] = {
            "run_id": run_id,
            "app_id": app.id,
            "app_name": app.name,
            "status": "pending",
            "queue_position": None,
            "created_at": now_iso(),
            "started_at": None,
            "finished_at": None,
            "elapsed_sec": None,
            "inputs": inputs,
            "inputs_resolved": inputs_resolved,
            "inputs_origin": inputs_origin or {},
            "input_mode": input_mode,
            "staging": staging,
            "options": options,
            "output_dir": str(output_dir),
            "progress": {
                "percent": 0.0,
                "stage_id": None,
                "stage_label": "排队中",
                "indeterminate": False,
            },
            "stages": stages,
            "logs": [],
            "artifacts": [],
            "summary": {},
            "summary_groups": [],
            "warnings": [],
            "error": None,
            "_stage_seq": 0,
            "_log_seq": 0,
        }
        with self._lock:
            self._runs[run_id] = run
            self._save(run_id, force=True)
        return public_run(run)

    # ---------------------------------------------------------- 读取
    def get(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            run = self._runs.get(run_id)
            return public_run(run) if run else None

    def raw(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            return self._runs.get(run_id)

    def list(
        self,
        *,
        status: list[str] | None = None,
        app_id: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        with self._lock:
            items = list(self._runs.values())
        if status:
            items = [item for item in items if item["status"] in status]
        if app_id:
            items = [item for item in items if item["app_id"] == app_id]
        items.sort(key=lambda item: item["created_at"], reverse=True)
        total = len(items)
        page = items[offset : offset + limit]
        return total, [summary_run(item) for item in page]

    def counts(self) -> dict[str, int]:
        with self._lock:
            items = list(self._runs.values())
        return {
            "running": sum(1 for item in items if item["status"] == "running"),
            "pending": sum(1 for item in items if item["status"] == "pending"),
            "total_runs": len(items),
        }

    def find_artifact(self, artifact_id: str) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with self._lock:
            for run in self._runs.values():
                for artifact in run["artifacts"]:
                    if artifact["artifact_id"] == artifact_id:
                        return run, artifact
        return None

    def get_artifact(
        self, run_id: str, artifact_id: str
    ) -> tuple[dict[str, Any], dict[str, Any]] | None:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return None
            for artifact in run["artifacts"]:
                if artifact["artifact_id"] == artifact_id:
                    return run, artifact
        return None

    # ---------------------------------------------------------- 更新
    def update(self, run_id: str, **fields: Any) -> dict[str, Any] | None:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return None
            run.update(fields)
            self._recalc(run)
            self._save(run_id)
            return public_run(run)

    def apply_event(self, run_id: str, event: dict[str, Any]) -> None:
        kind = event.get("type")
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            if kind == "stage":
                self._apply_stage(run, event)
            elif kind == "log":
                self._apply_log(run, event)
            elif kind == "summary":
                run["summary"].update(event.get("summary") or {})
                if event.get("summary_groups") is not None:
                    run["summary_groups"] = event["summary_groups"]
            elif kind == "artifact":
                run["artifacts"].append(
                    {
                        "artifact_id": event["artifact_id"],
                        "run_id": run_id,
                        "filename": event["filename"],
                        "path": event["path"],
                        "kind": event.get("kind", "result"),
                        "size_bytes": event.get("size_bytes", 0),
                        "description": event.get("description", ""),
                        "sheets": event.get("sheets", []),
                        "complete": event.get("complete", True),
                        "created_at": now_iso(),
                    }
                )
            elif kind == "warnings":
                for text in event.get("warnings") or []:
                    if text not in run["warnings"]:
                        run["warnings"].append(text)
            self._recalc(run)
            self._save(run_id)
            public = public_run(run)
        self.bus.publish(run_id, {**event, "run_id": run_id, "progress": public["progress"]})

    def _apply_stage(self, run: dict[str, Any], event: dict[str, Any]) -> None:
        stage_id = event.get("stage_id")
        for index, stage in enumerate(run["stages"]):
            if stage["id"] != stage_id:
                continue
            if event.get("status"):
                stage["status"] = event["status"]
            if event.get("detail") is not None:
                stage["detail"] = event["detail"]
            if event.get("items") is not None:
                stage["items"] = event["items"]
            stage["percent_in_stage"] = event.get("percent_in_stage")
            stage["indeterminate"] = bool(event.get("indeterminate"))
            if stage["status"] == "running" and not stage["started_at"]:
                stage["started_at"] = now_iso()
                run["_stage_seq"] = max(run.get("_stage_seq", 0), index + 1)
            if stage["status"] in ("done", "skipped", "failed") and not stage["finished_at"]:
                stage["finished_at"] = now_iso()
            break

    def _apply_log(self, run: dict[str, Any], event: dict[str, Any]) -> None:
        logs = run["logs"]
        # seq 用自增计数器: 裁剪后 len 变小, 不能拿 len+1 当 seq
        run["_log_seq"] = int(run.get("_log_seq") or 0) + 1
        logs.append(
            {
                "seq": run["_log_seq"],
                "ts": now_iso(),
                "level": event.get("level", "info"),
                "text": event.get("text", ""),
            }
        )
        if len(logs) > MAX_LOGS:
            overflow = len(logs) - MAX_LOGS
            kept: list[dict[str, Any]] = []
            for entry in logs:
                if overflow > 0 and entry["level"] == "info":
                    overflow -= 1
                    continue
                kept.append(entry)
            run["logs"] = kept if len(kept) <= len(logs) else logs[-MAX_LOGS:]

    def _recalc(self, run: dict[str, Any]) -> None:
        """唯一公式: 已完成权重 + 进行中阶段的权重×阶段内百分比。"""
        done_weight = 0.0
        run_weight = 0.0
        indeterminate = False
        current = None
        for stage in run["stages"]:
            weight = stage["weight"]
            status = stage["status"]
            if status in ("done", "skipped"):
                done_weight += weight
            elif status == "running":
                current = stage
                percent = stage["percent_in_stage"]
                if percent is None:
                    indeterminate = True
                else:
                    run_weight += weight * percent / 100.0
        status = run["status"]
        if status == "succeeded":
            percent = 100.0
        elif status == "pending":
            percent = 0.0
        else:
            percent = round(done_weight + run_weight, 1)
        run["progress"] = {
            "percent": max(0.0, min(100.0, percent)),
            "stage_id": current["id"] if current else None,
            "stage_label": current["label"]
            if current
            else ("完成" if status == "succeeded" else None),
            "indeterminate": indeterminate,
        }

    def finish(self, run_id: str, *, status: str, error: dict[str, Any] | None = None) -> None:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return
            run["status"] = status
            run["queue_position"] = None
            run["finished_at"] = now_iso()
            run["error"] = error
            if run["started_at"]:
                started = datetime.fromisoformat(run["started_at"])
                finished = datetime.fromisoformat(run["finished_at"])
                run["elapsed_sec"] = round((finished - started).total_seconds(), 1)
            if status == "failed":
                for stage in run["stages"]:
                    if stage["status"] == "running":
                        stage["status"] = "failed"
                        stage["finished_at"] = now_iso()
            self._recalc(run)
            self._save(run_id, force=True)
            public = public_run(run)
        self.bus.publish(
            run_id,
            {
                "type": "done" if status == "succeeded" else "error",
                "run_id": run_id,
                "status": status,
                "elapsed_sec": public["elapsed_sec"],
                "artifacts": public["artifacts"],
                "summary": public["summary"],
                "warnings": public["warnings"],
                "error": error,
                "progress": public["progress"],
            },
        )

    def mark_interrupted(self) -> int:
        """服务重启: 孤儿 pending/running 改写为 failed / E_INTERRUPTED。"""
        count = 0
        with self._lock:
            for run_id, run in self._runs.items():
                if run["status"] in ("running", "pending"):
                    run["status"] = "failed"
                    run["queue_position"] = None
                    run["finished_at"] = now_iso()
                    run["error"] = {
                        "code": "E_INTERRUPTED",
                        "message": "服务已重启,任务被中断",
                        "detail": None,
                        "run_id": run_id,
                    }
                    for stage in run["stages"]:
                        if stage["status"] == "running":
                            stage["status"] = "failed"
                            stage["finished_at"] = run["finished_at"]
                    self._recalc(run)
                    count += 1
                    self._save(run_id, force=True)
        return count

    def clear(self) -> dict[str, int]:
        """清空全部运行记录与落盘文件(活跃任务的后续事件因 run 不存在而被丢弃)。"""
        with self._lock:
            cleared = len(self._runs)
            self._runs = {}
            self._last_save = {}
        for path in _runs_dir().glob("*.json"):
            try:
                path.unlink()
            except OSError:
                pass
        return {"cleared": cleared}

    # ---------------------------------------------------------- 持久化
    def _save(self, run_id: str, *, force: bool = False) -> None:
        run = self._runs.get(run_id)
        if run is None:
            return
        now = time.monotonic()
        if not force and now - self._last_save.get(run_id, 0.0) < SAVE_THROTTLE_SEC:
            return
        self._last_save[run_id] = now
        try:
            runs_dir = _runs_dir()
            runs_dir.mkdir(parents=True, exist_ok=True)
            payload = {k: v for k, v in run.items() if not k.startswith("_")}
            target = runs_dir / f"{run_id}.json"
            partial = target.with_name(target.name + ".partial")
            partial.write_text(
                json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8"
            )
            os.replace(partial, target)
        except OSError:
            pass

    def load(self) -> int:
        runs_dir = _runs_dir()
        runs_dir.mkdir(parents=True, exist_ok=True)
        files = sorted(runs_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        loaded = 0
        with self._lock:
            for path in files[:KEEP_RUNS]:
                try:
                    run = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(run, dict) or "run_id" not in run:
                    continue
                run.setdefault("_stage_seq", 0)
                run.setdefault(
                    "_log_seq",
                    max((entry.get("seq") or 0 for entry in run.get("logs") or []), default=0),
                )
                self._runs[run["run_id"]] = run
                loaded += 1
            for path in files[KEEP_RUNS:]:
                try:
                    path.unlink()
                except OSError:
                    pass
        return loaded

    def prune(self) -> None:
        """进程内运行记录超过 KEEP_RUNS 条时丢最旧的。"""
        with self._lock:
            if len(self._runs) <= KEEP_RUNS:
                return
            ordered = sorted(self._runs.values(), key=lambda item: item["created_at"])
            for run in ordered[: len(ordered) - KEEP_RUNS]:
                run_id = run["run_id"]
                self._runs.pop(run_id, None)
                self._last_save.pop(run_id, None)
                try:
                    (_runs_dir() / f"{run_id}.json").unlink(missing_ok=True)
                except OSError:
                    pass
