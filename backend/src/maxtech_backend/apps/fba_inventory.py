"""应用: 库存库龄(逐文件提取 18 列 + 合计 → 合并成一张分片总表)。"""

from __future__ import annotations

from typing import Any

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.fba_inventory import pipeline
from maxtech_backend.tools.fba_inventory.merge_results import SHEET_ROW_LIMIT
from maxtech_backend.tools.fba_inventory.process_result import AGE_COLS, ATTR_COLS

_PATTERN = "亚马逊物流库存-自定义导出-*.xlsx"
_MAPPING: dict[str, str | None] = {name: name for name in [*ATTR_COLS, *AGE_COLS]}
_MAPPING["合计"] = None  # 计算列，与导出表原有的「合计」列无关


class _ExtractAsResultCtx:
    """merge=False 时没有合并总表，逐文件结果即最终交付物，改以 kind=result 上报。"""

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx

    def __getattr__(self, name: str) -> Any:
        if name == "write_artifact":

            def write_artifact(sheets: Any, **kwargs: Any) -> Any:
                if kwargs.get("kind") == "intermediate":
                    kwargs["kind"] = "result"
                return self._ctx.write_artifact(sheets, **kwargs)

            return write_artifact
        return getattr(self._ctx, name)


def _run(ctx: Any) -> None:
    if ctx.inputs.get("merge", True):
        pipeline.run(ctx)
    else:
        pipeline.run(_ExtractAsResultCtx(ctx))


def _preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    # 未显式传 merge 时按槽位默认值 True 计算超表上限告警
    return pipeline.preflight({"merge": True, **inputs}, shared_dirs)


APP = AppSpec(
    id="fba_inventory",
    name="库存库龄",
    tagline="提库龄列、算合计、只留大于零的行，再合并成一张总表",
    description=(
        "两步一次跑完：①逐文件提取 18 列 + 合计列，过滤「合计>0」，写「<原名> - 处理结果.xlsx」；"
        "②把本次提取生成的处理结果合并成一个 xlsx，按 "
        f"{SHEET_ROW_LIMIT:,} 数据行/sheet 分片。\n\n"
        "**CLI 的两个脚本仍独立可用**；网页默认读工作目录下的「库存库龄」，"
        "也可直接填 D:\\Download。合并会自动分片，不需要手工拆表。"
    ),
    icon="inventory",
    order=4,
    slots=(
        SlotSpec(
            id="input_dir",
            label="导出文件所在文件夹",
            kind="folder",
            required=True,
            accept=(".xlsx",),
            patterns=(_PATTERN,),
            alternatives=(),
            placeholder=r"D:\Download",
            hint="默认工作目录下的「库存库龄」；想沿用 CLI 目录可直接填 D:\\Download",
        ),
        SlotSpec(
            id="merge",
            label="合并成一张总表",
            kind="switch",
            required=False,
            default=True,
            patterns=(),
            alternatives=(),
            hint="关掉只做第一步，产物是每个文件一份「处理结果」",
        ),
    ),
    outputs=(
        OutputSpec(
            id="merged",
            label="合并结果",
            filename_pattern="亚马逊物流库存-处理结果-合并.xlsx",
            description=(
                f"按 {SHEET_ROW_LIMIT:,} 数据行/sheet 分片为 Sheet1…SheetN；列序 = 18 列 + 合计"
            ),
        ),
        OutputSpec(
            id="per_file",
            label="逐文件处理结果",
            filename_pattern="{stem} - 处理结果.xlsx",
            kind="intermediate",
            description=(
                "每个源文件一份，保留供核对；文件名中的 {stem} 为源文件 stem；"
                "关闭「合并」开关时作为最终结果以 result 上报"
            ),
        ),
    ),
    stages=(
        StageSpec("extract", "提取库龄并过滤", 60),
        StageSpec("merge", "合并成一张总表", 40),
    ),
    input_example={
        "slot_values": {"input_dir": r"D:\Download"},
        "files": [
            {
                "name": "亚马逊物流库存-自定义导出-2025.11.01.xlsx",
                "source": "库存导出",
                "note": "导出原表约 103 列，工具只取 18 列",
            },
            {
                "name": "亚马逊物流库存-自定义导出-2025.11.15.xlsx",
                "source": "库存导出",
                "note": "多个文件会被合并",
            },
        ],
        "note": "默认取工作目录\\库存库龄；填 D:\\Download 可沿用 CLI 的目录习惯",
    },
    output_example={
        "artifacts": [
            {
                "filename": "亚马逊物流库存-处理结果-合并.xlsx",
                "description": "Sheet1…SheetN 分片总表",
                "sheets": [
                    {
                        "name": "Sheet1",
                        "columns": [*ATTR_COLS, *AGE_COLS, "合计"],
                        "sample_rows": [
                            [
                                "2025-11-01 09:00",
                                "2025-11-01",
                                "US01",
                                "US",
                                "SKU-001",
                                "MSKU-001",
                                "FNSKU-001",
                                120,
                                0,
                                80,
                                40,
                                0,
                                0,
                                0,
                                0,
                                0,
                                0,
                                0,
                                0,
                                240,
                            ]
                        ],
                        "note": "按文件整块贪心分组；实测 218.9 万行拆 3 个 sheet",
                    }
                ],
            },
            {
                "filename": "亚马逊物流库存-自定义导出-2025.11.01 - 处理结果.xlsx",
                "description": "单文件提取结果",
                "sheets": [
                    {
                        "name": "Sheet1",
                        "columns": [*ATTR_COLS, *AGE_COLS, "合计"],
                        "sample_rows": [],
                        "note": "合计<=0 的行已过滤；关闭合并开关时只产出这些文件",
                    }
                ],
            },
        ],
        "note": "合计含重叠库龄段（沿用既有口径），单张表超限自动拆 Sheet1…SheetN",
    },
    run=_run,
    preflight=_preflight,
    data_sources=(
        SourceSpec(
            name="库存导出",
            channel="亚马逊后台",
            patterns=(_PATTERN,),
            mapping=dict(_MAPPING),
            sheet="",
            latest=False,
            required=True,
            export_hint=(
                "亚马逊后台 → 库存 → 亚马逊物流库存 → 自定义导出（导出原表约 103 列），"
                "文件放进工作目录\\库存库龄；也可直接填 D:\\Download"
            ),
            note=(
                "第一步只取 7 个属性列 + 11 个库龄段列；合计由工具计算（11 段直接求和，含重叠段，"
                "沿用既有口径），只保留 合计>0；第二步合并自动生成，不用手工准备处理结果文件"
            ),
        ),
    ),
    input_folder="库存库龄",
    primary_slot="input_dir",
    output_dir_name="库存库龄",
    tidy_patterns=(_PATTERN,),
)
