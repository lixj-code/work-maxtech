"""配置与输出路径规则(§7.6)。

目录模型:
- **工作目录** ``x``: 一个数据批次的总目录, 默认 ``D:\\待整理\\7``, 可随时切换
- 每个应用只读 ``x\\<输入子目录>``(子目录名由应用自己声明), 例如 ``x\\关系表``
- 所有产物写 ``x\\outputs\\<应用名> yyyy-mm-dd HHMM``

运行记录与上传暂存落 ``backend/state/``(不进仓库, 已加进 .gitignore)。
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_ROOT = Path(__file__).resolve().parents[2]
STATE_DIR = BACKEND_ROOT / "state"
RUNS_DIR = STATE_DIR / "runs"
UPLOADS_DIR = STATE_DIR / "uploads"
CONFIG_PATH = STATE_DIR / "config.json"

DEFAULT_WORKSPACE = r"D:\待整理\7"
DEFAULT_MAX_CONCURRENT = 2
MAX_CONCURRENT_LIMIT = 4
MAX_RECENT_ROOTS = 8
OUTPUTS_DIR_NAME = "outputs"
# 多 AI 泳道: 设了就把产物目录整体搬走
OUTPUTS_ENV = "WB_OUTPUTS_DIR"

MAX_UPLOAD_FILE_BYTES = 500 * 1024 * 1024
MAX_UPLOAD_BATCH_BYTES = 2 * 1024 * 1024 * 1024
UPLOAD_EXPIRE_HOURS = 24


@dataclass
class Config:
    # 工作目录 x: 应用各自读 x\<输入子目录>, 产物写 x\outputs\
    workspace: str = DEFAULT_WORKSPACE
    max_concurrent: int = DEFAULT_MAX_CONCURRENT
    upload_max_file_bytes: int = MAX_UPLOAD_FILE_BYTES
    upload_max_batch_bytes: int = MAX_UPLOAD_BATCH_BYTES
    upload_expire_hours: int = UPLOAD_EXPIRE_HOURS
    # 以下为内部字段, 不进 GET /api/config
    shared_dirs: list[str] = field(default_factory=list)
    recent_roots: list[str] = field(default_factory=list)
    extra_input_dirs: list[str] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """``GET /api/config`` 的返回体(契约 v1)。"""
        return {
            "workspace": self.workspace,
            "max_concurrent": self.max_concurrent,
            "upload_limits": {
                "max_file_bytes": self.upload_max_file_bytes,
                "max_batch_bytes": self.upload_max_batch_bytes,
                "expire_hours": self.upload_expire_hours,
            },
        }


def load_config() -> Config:
    """当前进程用的配置: 配置文件 → 环境变量覆盖 → 合法性兜底。"""
    config = Config()
    if CONFIG_PATH.exists():
        try:
            raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            raw = {}
        if isinstance(raw, dict):
            known = {k: v for k, v in raw.items() if k in Config.__annotations__}
            known.pop("extra", None)
            for key, value in known.items():
                setattr(config, key, value)
    for key in ("shared_dirs", "recent_roots", "extra_input_dirs"):
        value = getattr(config, key)
        if not isinstance(value, list):
            setattr(config, key, [])
            continue
        setattr(config, key, [str(item) for item in value if str(item).strip()])
    override = os.environ.get("WB_WORKSPACE", "").strip().strip('"')
    if override:
        config.workspace = override
    if not (1 <= int(config.max_concurrent) <= MAX_CONCURRENT_LIMIT):
        config.max_concurrent = DEFAULT_MAX_CONCURRENT
    return config


def save_config(config: Config) -> None:
    """落盘完整配置(含内部字段); ``to_dict`` 只对外暴露契约字段。"""
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "workspace": config.workspace,
        "max_concurrent": config.max_concurrent,
        "upload_max_file_bytes": config.upload_max_file_bytes,
        "upload_max_batch_bytes": config.upload_max_batch_bytes,
        "upload_expire_hours": config.upload_expire_hours,
        "shared_dirs": list(config.shared_dirs),
        "recent_roots": list(config.recent_roots),
        "extra_input_dirs": list(config.extra_input_dirs),
    }
    tmp = CONFIG_PATH.with_name(CONFIG_PATH.name + ".partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, CONFIG_PATH)


# ------------------------------------------------------------------ 路径与命名
def _safe_component(text: str, fallback: str = "未命名") -> str:
    """目录名里不能出现的字符换成下划线,空格压成单个。"""
    cleaned = "".join("_" if char in '<>:"/\\|?*' else char for char in str(text or ""))
    cleaned = " ".join(cleaned.split()).strip(" .")
    return cleaned or fallback


def _unique_dir(parent: Path, base: str) -> Path:
    """同名已存在就加 -2 / -3,不用随机串,保证名字始终可读。"""
    candidate = parent / base
    index = 2
    while candidate.exists():
        candidate = parent / f"{base}-{index}"
        index += 1
    return candidate


def run_dir_name(app_label: str, when: datetime | None = None) -> str:
    """输出目录名: ``关系表 2026-11-24 1113``。

    时间用 HHMM 而不是 HH:MM —— Windows 文件名不允许冒号;
    日期与时间之间留一个空格,资源管理器里按名称排序就是时间顺序。
    """
    when = when or datetime.now()
    return f"{_safe_component(app_label, '任务')} {when.strftime('%Y-%m-%d %H%M')}"


def workspace_root(root: str | Path | None = None) -> Path:
    """工作目录 x; 传空则取配置里的。"""
    text = str(root or "").strip().strip('"')
    if not text:
        text = load_config().workspace
    return Path(text).expanduser()


def workspace_input_dir(root: str | Path | None, folder: str = "") -> Path:
    """应用输入目录: ``x\\<folder>``; folder 为空就是 x 本身。"""
    base = workspace_root(root)
    cleaned = _safe_component(folder, "") if folder else ""
    return base / cleaned if cleaned else base


def workspace_outputs_dir(root: str | Path | None = None) -> Path:
    """产物根目录: 默认 ``x\\outputs``; 环境变量 ``WB_OUTPUTS_DIR`` 可整体改掉。"""
    override = os.environ.get(OUTPUTS_ENV, "").strip().strip('"')
    if override:
        return Path(override).expanduser()
    return workspace_root(root) / OUTPUTS_DIR_NAME


def workspace_output_dir(
    root: str | Path | None, app_label: str, when: datetime | None = None
) -> Path:
    """产物目录: ``x\\outputs\\<应用名> yyyy-mm-dd HHMM``, 撞名加 -2。"""
    return _unique_dir(workspace_outputs_dir(root), run_dir_name(app_label, when))


def ensure_workspace(
    root: str | Path | None, folders: list[str] | tuple[str, ...] = ()
) -> dict[str, Any]:
    """建好工作目录、各应用输入子目录与 outputs。已存在的原样保留。"""
    base = workspace_root(root)
    base.mkdir(parents=True, exist_ok=True)
    created: list[str] = []
    existing: list[str] = []
    targets: list[Path] = []
    for folder in folders:
        cleaned = _safe_component(folder, "") if str(folder or "").strip() else ""
        if cleaned:
            targets.append(base / cleaned)
    targets.append(base / OUTPUTS_DIR_NAME)
    for target in targets:
        try:
            if target.is_dir():
                existing.append(str(target))
                continue
            target.mkdir(parents=True, exist_ok=True)
            created.append(str(target))
        except OSError:
            continue
    return {"root": str(base), "created": created, "existing": existing}


def remember_root(config: Config, root: str | Path) -> None:
    """把目录记进最近使用列表(去重、最新的在最前)。"""
    text = str(root)
    roots = [item for item in config.recent_roots if item != text]
    config.recent_roots = [text, *roots][:MAX_RECENT_ROOTS]


def open_in_explorer(path: str | Path, *, select: bool = False) -> None:
    """打开目录(或选中文件)。非交互会话下会抛 OSError, 由调用方转 E_NOT_OPENABLE。"""
    target = str(path)
    if select:
        subprocess.Popen(["explorer", f"/select,{target}"])
    elif os.name == "nt":
        os.startfile(target)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", target])


def ensure_state_dirs() -> None:
    """建好 ``backend/state/`` 下的运行记录与上传暂存目录。"""
    for path in (STATE_DIR, RUNS_DIR, UPLOADS_DIR):
        path.mkdir(parents=True, exist_ok=True)
