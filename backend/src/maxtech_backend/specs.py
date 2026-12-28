"""任务契约 · 声明层: 应用/阶段/槽位/产物/数据来源的规格。

设计目标: 工具的业务代码一行不改, 只把 main() 里的"在哪找文件 / 写到哪 / 进度报给谁"
变成可传参、可回调。

主进程只读这一层; 不含任何 I/O, 也不 import 任何运行时模块。
契约版本 v1 —— 字段名与前端 TS 类型严格一致, 改动必须两端同步。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:  # 只为类型标注, 运行时不导入, 保持本模块纯声明
    from maxtech_backend.execution import RunContext

SlotKind = Literal["folder", "file", "files", "text", "number", "switch", "select"]
StageStatus = Literal["pending", "running", "done", "skipped", "failed"]
ArtifactKind = Literal["result", "intermediate", "dump"]
LogLevel = Literal["info", "warn", "error"]
# 页面模板: merge=合并/计算型(准备数据 → 处理), download=采集/下载型(选源 → 建任务)
TemplateKind = Literal["merge", "download"]

MAX_LOGS = 2000  # 每个 run 最多留 2000 条: 超限丢最早 info, warn/error 永不丢
PROGRESS_THROTTLE_SEC = 0.1  # 进度上报节流


@dataclass(frozen=True)
class StageSpec:
    id: str
    label: str
    weight: int  # 同一 AppSpec 内 weight 之和必须 == 100(注册时校验)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "weight": self.weight}


@dataclass(frozen=True)
class SlotSpec:
    id: str
    label: str
    kind: SlotKind
    required: bool = False
    default: Any = None
    placeholder: str | None = None
    hint: str | None = None
    accept: tuple[str, ...] = (".xlsx", ".xls", ".csv")
    patterns: tuple[str, ...] = ()
    multiple: bool = False
    min_files: int | None = None
    max_files: int | None = None
    alternatives: tuple[str, ...] = ()
    input_modes: tuple[str, ...] = ("upload_folder", "upload_files", "path")
    # select 槽的可选值(按顺序展示); 别的 kind 不用
    options: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "kind": self.kind,
            "required": self.required,
            "default": self.default,
            "placeholder": self.placeholder,
            "hint": self.hint,
            "accept": list(self.accept),
            "patterns": list(self.patterns),
            "multiple": self.multiple,
            "min_files": self.min_files,
            "max_files": self.max_files,
            "alternatives": list(self.alternatives),
            "input_modes": list(self.input_modes),
            "options": list(self.options),
        }


@dataclass(frozen=True)
class OutputSpec:
    id: str
    label: str
    filename_pattern: str
    description: str = ""
    kind: ArtifactKind = "result"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "label": self.label,
            "filename_pattern": self.filename_pattern,
            "description": self.description,
            "kind": self.kind,
        }


@dataclass(frozen=True)
class SourceSpec:
    """一类输入来源的说明(数据准备页用: 用哪些表 / 怎么导出 / 原始字段叫什么)。

    只做展示,不参与运行;字段清单直接由工具侧的来源注册表生成,避免文档与实现脱节。
    """

    name: str
    channel: str = ""
    patterns: tuple[str, ...] = ()
    # 统一字段 → 原始列名;None 表示这个来源没有该字段
    mapping: dict[str, str | None] = field(default_factory=dict)
    sheet: str = ""
    all_sheets: bool = False
    latest: bool = False
    required: bool = False
    export_hint: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "channel": self.channel,
            "patterns": list(self.patterns),
            "mapping": {key: value for key, value in self.mapping.items()},
            "sheet": self.sheet,
            "all_sheets": self.all_sheets,
            "latest": self.latest,
            "required": self.required,
            "export_hint": self.export_hint,
            "note": self.note,
        }


@dataclass(frozen=True)
class RunActionSpec:
    """任务卡片上的次要按钮: 拿「已结束的任务」当输入, 再起一个新任务。

    ``build(run)`` 返回新任务的输入; 返回 None 表示这条任务现在不该出现这个按钮。
    """

    id: str
    label: str
    hint: str = ""
    build: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None

    def inputs_for(self, run: dict[str, Any]) -> dict[str, Any] | None:
        if self.build is None:
            return None
        try:
            return self.build(run)
        except Exception:  # noqa: BLE001 - 判据算不出来就当按钮不可用, 不该把列表接口打挂
            return None

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "hint": self.hint}


@dataclass(frozen=True)
class AppSpec:
    id: str
    name: str
    tagline: str
    description: str
    icon: str
    order: int
    slots: tuple[SlotSpec, ...]
    outputs: tuple[OutputSpec, ...]
    stages: tuple[StageSpec, ...]
    input_example: dict[str, Any]
    output_example: dict[str, Any]
    run: Callable[[RunContext], None]
    preflight: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    # 选项变化的轻量预览, 不碰网络, 只算名字
    preview: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    data_sources: tuple[SourceSpec, ...] = ()
    run_actions: tuple[RunActionSpec, ...] = ()
    # 应用分组名: 总览页与侧栏按它分段展示(默认「数据处理」,原报告类应用自声明)
    category: str = "数据处理"
    # 页面模板: 默认合并型; 从外部系统采集/下载的任务声明 download, 前端换成采集台布局
    template: TemplateKind = "merge"
    # —— 工作目录约定(每个应用自己声明,核心层不认识具体应用) ——
    # 输入子目录名, 相对工作目录 x; 空表示直接用 x 本身
    input_folder: str = ""
    # 哪个槽位接收「x\<input_folder>」; 空表示不自动填
    primary_slot: str = ""
    # 输出目录名前缀, 默认用应用名
    output_dir_name: str = ""
    # 归位用: 哪些文件名属于这个应用的输入(工作目录根下的散表可一键移进子目录)
    tidy_patterns: tuple[str, ...] = ()

    @property
    def total_weight(self) -> int:
        return sum(stage.weight for stage in self.stages)

    @property
    def output_label(self) -> str:
        """输出目录名用的前缀: ``关系表 2026-11-24 1113``。"""
        return self.output_dir_name or self.name

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "tagline": self.tagline,
            "description": self.description,
            "icon": self.icon,
            "order": self.order,
            "category": self.category,
            "template": self.template,
            "slots": [slot.to_dict() for slot in self.slots],
            "outputs": [output.to_dict() for output in self.outputs],
            "stages": [stage.to_dict() for stage in self.stages],
            "data_sources": [source.to_dict() for source in self.data_sources],
            "run_actions": [action.to_dict() for action in self.run_actions],
            "input_folder": self.input_folder,
            "primary_slot": self.primary_slot,
            "output_dir_name": self.output_label,
            "tidy_patterns": list(self.tidy_patterns),
            "docs": {
                "guide_url": f"/docs/{self.id}",
                "input_example": self.input_example,
                "output_example": self.output_example,
            },
        }
