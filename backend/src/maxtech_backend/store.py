"""任务状态中心: 单一真相源, REST 与 SSE 都读这里。

worker 子进程通过 runner 转发事件进来, 本模块负责把事件合并进 Run 对象、
按权重算总进度, 再交给 EventBus 广播。
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from maxtech_backend import config as config_mod
from maxtech_backend.event_bus import EventBus
from maxtech_backend.run_view import now_iso, public_run, summary_run
from maxtech_backend.specs import MAX_LOGS, AppSpec

KEEP_RUNS = 50
RUN_RETENTION_DAYS = 30
CLEANUP_INTERVAL_SEC = 60.0
SAVE_THROTTLE_SEC = 1.0

__all__ = ["EventBus", "RunStore", "now_iso"]


def _runs_dir() -> Path:
    return config_mod.RUNS_DIR


def _parse_iso(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.astimezone()
    return parsed


def _in_date_range(
    created_at: Any, date_from: date | None, date_to: date | None
) -> bool:
    parsed = _parse_iso(created_at)
    if parsed is None:
        return False
    day = parsed.date()
    if date_from is not None and day < date_from:
        return False
    if date_to is not None and day > date_to:
        return False
    return True


def _is_expired(run: dict[str, Any], cutoff: datetime) -> bool:
    if run.get("status") in ("pending", "running"):
        return False
    created = _parse_iso(run.get("created_at"))
    if created is None:
        return False
    return created < cutoff


def _dir_key(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return os.path.normcase(str(Path(text).resolve()))
    except (OSError, RuntimeError):
        return os.path.normcase(os.path.normpath(text))


def _try_remove_output_dir(value: Any) -> str:
    """尝试删除 outputs 根下的生成输出目录。

    返回 ``removed``(已删) / ``missing``(本就不存在) / ``skipped``(不在可删范围, 不删)
    / ``failed``(删除失败, 如文件被占用; 调用方应保留记录下次重试)。
    """
    text = str(value or "").strip()
    if not text:
        return "missing"
    try:
        path = Path(text).resolve()
        outputs_root = config_mod.workspace_outputs_dir(None).resolve()
    except (OSError, RuntimeError):
        return "skipped"
    if path == outputs_root:
        return "skipped"
    if not path.exists():
        return "missing"
    if not path.is_dir():
        return "skipped"
    # 输出目录必须是 outputs 根的直接子目录
    if path.parent != outputs_root:
        return "skipped"
    shared = [Path(item) for item in config_mod.load_config().shared_dirs if str(item).strip()]
    # 不能删这些目录本身或其祖先
    protected = (
        config_mod.workspace_root(None),
        config_mod.UPLOADS_DIR,
        config_mod.STATE_DIR,
        *shared,
    )
    for root in protected:
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError):
            continue
        if path == resolved or path in resolved.parents:
            return "skipped"
    # 不能删暂存/状态/共享目录里的东西(工作目录是 outputs 的祖先, 不在这一组)
    for root in (config_mod.UPLOADS_DIR, config_mod.STATE_DIR, *shared):
        try:
            resolved = root.resolve()
        except (OSError, RuntimeError):
            continue
        if resolved in path.parents:
            return "skipped"
    shutil.rmtree(path, ignore_errors=True)
    return "removed" if not path.exists() else "failed"


class RunStore:
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._runs: dict[str, dict[str, Any]] = {}
        self._lock = threading.RLock()
        self._last_save: dict[str, float] = {}
        self._last_cleanup: float | None = None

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
        date_from: date | None = None,
        date_to: date | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> tuple[int, list[dict[str, Any]]]:
        with self._lock:
            items = list(self._runs.values())
        if status:
            items = [item for item in items if item["status"] in status]
        if app_id:
            items = [item for item in items if item["app_id"] == app_id]
        if date_from is not None or date_to is not None:
            items = [
                item
                for item in items
                if _in_date_range(item.get("created_at"), date_from, date_to)
            ]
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

    def cleanup_expired(
        self, *, days: int = RUN_RETENTION_DAYS, now: datetime | None = None
    ) -> dict[str, int]:
        """删除超过保留期的已结束任务: 先删独占输出目录, 再删记录 JSON。

        共享的输出目录(如领星「下载」子任务沿用父任务目录)只要还有未过期任务引用就保留;
        输出目录必须位于 outputs 根下且不在工作目录输入区/上传暂存/状态目录里才会被删除;
        目录删除失败(如被 Excel 占用)时保留记录, 下次清理重试。
        """
        self._last_cleanup = time.monotonic()
        if days <= 0:
            return {"removed": 0, "outputs_removed": 0}
        reference = now or datetime.now().astimezone()
        if reference.tzinfo is None:
            reference = reference.astimezone()
        cutoff = reference - timedelta(days=days)
        runs_dir = _runs_dir()
        expired: dict[str, dict[str, Any]] = {}
        with self._lock:
            for run_id, run in list(self._runs.items()):
                if _is_expired(run, cutoff):
                    expired[run_id] = run
        # 磁盘上存在但未加载进内存的过期记录也一并清理
        if runs_dir.exists():
            for path in runs_dir.glob("*.json"):
                run_id = path.stem
                if run_id in expired:
                    continue
                try:
                    run = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(run, dict) and _is_expired(run, cutoff):
                    expired[run_id] = run
        # 仍被保留(未过期)记录引用的输出目录不能删
        kept_dirs: set[str] = set()
        with self._lock:
            kept_runs = [run for run_id, run in self._runs.items() if run_id not in expired]
        for run in kept_runs:
            key = _dir_key(run.get("output_dir"))
            if key:
                kept_dirs.add(key)
        if runs_dir.exists():
            for path in runs_dir.glob("*.json"):
                run_id = path.stem
                if run_id in expired:
                    continue
                try:
                    run = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(run, dict):
                    key = _dir_key(run.get("output_dir"))
                    if key:
                        kept_dirs.add(key)
        # 按输出目录分组: 同一目录被多条过期记录引用时一起删, 删失败则都保留记录
        by_dir: dict[str, list[dict[str, Any]]] = {}
        removable: list[dict[str, Any]] = []
        for run in expired.values():
            key = _dir_key(run.get("output_dir"))
            if not key or key in kept_dirs:
                removable.append(run)
            else:
                by_dir.setdefault(key, []).append(run)
        outputs_removed = 0
        for runs in by_dir.values():
            outcome = _try_remove_output_dir(runs[0].get("output_dir"))
            if outcome == "failed":
                continue
            if outcome == "removed":
                outputs_removed += 1
            removable.extend(runs)
        removable_ids = [run["run_id"] for run in removable]
        with self._lock:
            for run_id in removable_ids:
                self._runs.pop(run_id, None)
                self._last_save.pop(run_id, None)
        for run_id in removable_ids:
            try:
                (runs_dir / f"{run_id}.json").unlink(missing_ok=True)
            except OSError:
                pass
        return {"removed": len(removable_ids), "outputs_removed": outputs_removed}

    def cleanup_expired_throttled(
        self,
        *,
        days: int = RUN_RETENTION_DAYS,
        interval_sec: float = CLEANUP_INTERVAL_SEC,
        now: datetime | None = None,
    ) -> dict[str, int]:
        """按时间间隔节流的清理, 供高频查询接口使用。"""
        last = self._last_cleanup
        if last is not None and time.monotonic() - last < interval_sec:
            return {"removed": 0, "outputs_removed": 0}
        return self.cleanup_expired(days=days, now=now)
