"""应用: 库存状况报告(按「站点 + 日期」把原始 TSV 合并成独立 xlsx)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.fba_inventory_health_report import pipeline
from maxtech_backend.tools.fba_inventory_health_report.constants import PATTERN

APP = AppSpec(
    id="fba_inventory_health_report",
    name="库存状况报告",
    tagline="按站点·日期合并原始报告，第一列记源文件名",
    description=(
        "把亚马逊后台「库存状况报告」导出的原始 TSV 按「站点 + 日期」合并：\n"
        "①从文件名解析站点(第二段)与结束日期；②同一「站点-日期」的多个店铺文件合并成一个 xlsx，"
        "第一列加「文件名」用于追溯来源。\n\n"
        "站点和日期都来自文件名，不依赖表格内容；不同站点列数不同(US 99 列、ES/IT 93 列、"
        "AU 71 列、JP 87 列)，工具按站点分组后各自对齐，不改动原报告任何列。"
    ),
    icon="inventory",
    order=5,
    category="亚马逊原报告-合并",
    slots=(
        SlotSpec(
            id="input_dir",
            label="报告所在文件夹",
            kind="folder",
            required=True,
            accept=(".txt", ".tsv", ".csv"),
            patterns=(PATTERN,),
            alternatives=(),
            placeholder="工作目录\\库存状况报告",
            hint=(
                "放「库存状况报告」原始导出文件(.txt，Tab 分隔)；默认读工作目录下的「库存状况报告」"
            ),
        ),
    ),
    outputs=(
        OutputSpec(
            id="grouped",
            label="按站点-日期合并结果",
            filename_pattern="fba_inventory {站点} {日期}.xlsx",
            description="每个「站点-日期」组合一个文件，第一列「文件名」为源文件",
        ),
    ),
    stages=(
        StageSpec("group", "解析文件名并分组", 40),
        StageSpec("merge", "合并写出", 60),
    ),
    input_example={
        "slot_values": {"input_dir": "工作目录\\库存状况报告"},
        "files": [
            {
                "name": "AME-US-NA_库存状况报告_..._2026-11-26 23_59_59_....txt",
                "source": "库存状况报告",
                "note": "站点=US，日期=2026-11-26",
            },
            {
                "name": "AVO-US-NA_库存状况报告_..._2026-11-26 23_59_59_....txt",
                "source": "库存状况报告",
                "note": "同为 US 站点、2026-11-26，会与上一个文件合并",
            },
        ],
        "note": "站点取文件名第二段(AME-US-NA → US)，日期取结束时间戳的日期",
    },
    output_example={
        "artifacts": [
            {
                "filename": "fba_inventory US 2026-11-26.xlsx",
                "description": "US 站点 2026-11-26 的所有店铺文件合并结果",
                "sheets": [
                    {
                        "name": "Sheet1",
                        "columns": ["文件名", "snapshot-date", "sku", "fnsku", "asin", "…"],
                        "sample_rows": [],
                        "note": "第一列「文件名」为源文件，其余为原报告全部列",
                    }
                ],
            },
        ],
        "note": "每个站点-日期组合产出一个文件",
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    data_sources=(
        SourceSpec(
            name="库存状况报告",
            channel="亚马逊后台",
            patterns=(PATTERN,),
            mapping={},
            sheet="",
            latest=False,
            required=True,
            export_hint=(
                "亚马逊后台 → 报告 → 库存 → 库存状况报告(FBA Inventory Health Report) → 导出"
                "(.txt 的 Tab 分隔文件)，放进工作目录\\库存状况报告"
            ),
            note=(
                "原始是 TSV(Tab 分隔)。站点取文件名第二段(AME-US-NA → US)，日期取结束时间戳；"
                "同一站点-日期的多个店铺文件合并，第一列加「文件名」追溯来源"
            ),
        ),
    ),
    input_folder="库存状况报告",
    primary_slot="input_dir",
    output_dir_name="库存状况报告",
    tidy_patterns=(PATTERN,),
)
