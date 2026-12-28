"""应用: 三合一汇总(利润/销量/销额 按 站点+SPU 加总)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.three_in_one import pipeline
from maxtech_backend.tools.three_in_one.constants import INPUT_PATTERN

_THREE_MAPPING = {"站点": "站点", "SPU": "SPU", "数据列": "第 8 列起全部列"}

APP = AppSpec(
    id="three_in_one",
    name="三合一汇总",
    tagline="把利润、销量、销额三张工作表按「站点+SPU」加总成一张",
    description=(
        "读一个「三合一」工作簿里的 利润 / 销量 / 销额 三张工作表,按「站点+SPU」求和,"
        "输出一张汇总表(合计降序)。\n\n"
        "**要求**:工作簿必须同时含这三张工作表,表头在第 1 行,第 8 列起是数据列;"
        "「利润」按绝对值参与汇总。\n\n"
        "**不支持 csv**:一个 csv 只有一张表,装不下三张工作表,请用 xlsx 或 xls。"
    ),
    icon="merge",
    order=3,
    slots=(
        SlotSpec(
            id="source_file",
            label="三合一文件",
            kind="file",
            required=False,
            accept=(".xlsx", ".xls"),
            placeholder=r"D:\待整理\7\三合一-2026-11.xlsx",
            hint="直接指定具体文件(必须放在输入目录里),填了就不用管下面的文件夹",
            alternatives=("input_dir",),
        ),
        SlotSpec(
            id="input_dir",
            label="输入目录",
            kind="folder",
            required=False,
            placeholder=r"D:\待整理\7",
            hint="不指定文件时,目录里只能有一份「三合一-*.xlsx」;多份请指定,不按修改时间挑",
            alternatives=("source_file",),
        ),
    ),
    outputs=(
        OutputSpec(
            id="result",
            label="汇总结果",
            filename_pattern="{stem}-合并结果.xlsx",
            description="一张表:站点、SPU、各数据列合计,按合计降序",
        ),
    ),
    stages=(
        StageSpec("read", "打开并校验工作簿", 10),
        StageSpec("merge", "三表汇总", 75),
        StageSpec("write", "写出结果文件", 15),
    ),
    input_example={
        "slot_values": {"source_file": r"D:\待整理\7\三合一-2026-11.xlsx", "input_dir": None},
        "files": [
            {
                "name": "三合一-2026-11.xlsx",
                "source": "三合一文件",
                "note": "需含 利润/销量/销额 三张表",
            }
        ],
        "note": "也可以只填文件夹;目录里只留一份,多份需指定",
    },
    output_example={
        "artifacts": [
            {
                "filename": "三合一-2026-11-合并结果.xlsx",
                "description": "单表汇总",
                "sheets": [
                    {
                        "name": "站点SPU汇总",
                        "columns": ["站点", "SPU", "利润", "销量", "销额"],
                        "sample_rows": [["US", "SPU-IP15", 128340.5, 1860, 98234.0]],
                        "note": "按合计降序,利润取绝对值",
                    }
                ],
            }
        ],
        "note": "行数 = 站点 × SPU 去重组合数",
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    input_folder="三合一合并",
    primary_slot="input_dir",
    output_dir_name="三合一合并",
    tidy_patterns=(INPUT_PATTERN,),
    data_sources=tuple(
        SourceSpec(
            name=name,
            channel="三合一工作簿",
            patterns=("三合一-*.xlsx",),
            mapping=dict(_THREE_MAPPING),
            sheet=name,
            latest=False,
            required=True,
            export_hint="后台「站点+SPU 汇总」导出,一个工作簿里放 利润 / 销量 / 销额 三张工作表",
            note="利润按绝对值参与汇总" if name == "利润" else "按 站点+SPU 直接加总",
        )
        for name in ("利润", "销量", "销额")
    ),
)
