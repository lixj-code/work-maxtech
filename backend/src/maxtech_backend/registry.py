"""应用注册表: 扫描 ``maxtech_backend/apps/*.py`` 收集 AppSpec 并做启动校验。

校验失败直接抛 ``RegistryError``(比运行时界面错乱好):
- 每个模块必须导出 ``APP: AppSpec``
- id 唯一
- 每个 app 的 stages 权重之和必须 == 100
- stages 非空、无重复 id
- run 可调用、slot id 不重复

``_`` 开头的模块(如 ``_catalog.py``)是公共素材, 不当作应用。
"""

from __future__ import annotations

import importlib
import pkgutil
from pathlib import Path

from maxtech_backend.specs import AppSpec

_APPS: dict[str, AppSpec] | None = None


class RegistryError(RuntimeError):
    """应用声明不合法(权重和不对、id 重复等)。"""


def _apps_dir() -> Path:
    return Path(__file__).resolve().parent / "apps"


def _sort_key(app: AppSpec) -> tuple[str, int, str]:
    return (app.category, app.order, app.id)


def _scan() -> dict[str, AppSpec]:
    found: dict[str, AppSpec] = {}
    for module_info in pkgutil.iter_modules([str(_apps_dir())]):
        if module_info.name.startswith("_"):
            continue
        module = importlib.import_module(f"maxtech_backend.apps.{module_info.name}")
        app = getattr(module, "APP", None)
        if not isinstance(app, AppSpec):
            raise RegistryError(f"apps/{module_info.name}.py 没有导出 AppSpec 类型的 APP")
        _validate(app)
        if app.id in found:
            raise RegistryError(f"app_id 重复: {app.id}")
        found[app.id] = app
    return dict(sorted(found.items(), key=lambda item: _sort_key(item[1])))


def _validate(app: AppSpec) -> None:
    if not app.stages:
        raise RegistryError(f"[{app.id}] stages 不能为空")
    stage_ids = [stage.id for stage in app.stages]
    if len(stage_ids) != len(set(stage_ids)):
        raise RegistryError(f"[{app.id}] stage id 重复: {stage_ids}")
    total = app.total_weight
    if total != 100:
        raise RegistryError(f"[{app.id}] stages 权重之和必须为 100,实际 {total}")
    if not callable(app.run):
        raise RegistryError(f"[{app.id}] run 不可调用")
    slot_ids = [slot.id for slot in app.slots]
    if len(slot_ids) != len(set(slot_ids)):
        raise RegistryError(f"[{app.id}] slot id 重复: {slot_ids}")


def all_apps() -> dict[str, AppSpec]:
    """全部应用, 按 ``(category, order, id)`` 排序; 结果缓存到进程内。"""
    global _APPS
    if _APPS is None:
        _APPS = _scan()
    return _APPS


def get_app(app_id: str) -> AppSpec:
    """按 id 取应用; 未知 id 抛 ``KeyError``。"""
    app = all_apps().get(app_id)
    if app is None:
        raise KeyError(app_id)
    return app


def reload() -> None:
    """清缓存, 下次访问重新扫描(改完 apps/*.py 不用重启进程)。"""
    global _APPS
    _APPS = None
