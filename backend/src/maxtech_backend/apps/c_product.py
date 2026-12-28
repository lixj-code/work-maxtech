"""应用: C类产品(各站点「库存监测」→ 分类含 C 的 MSKU 清单)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.c_product import pipeline
from maxtech_backend.tools.c_product.constants import (
    CATEGORY_COLUMN,
    CATEGORY_KEYWORD,
    INPUT_FOLDER,
    MSKU_COLUMN,
    OUT_SHEET,
    PATTERN,
    SHEET_NAME,
    SITE_ORDER,
    output_name,
)

_OUT = output_name()

APP = AppSpec(
    id="c_product",
    name="C类产品",
    tagline="各站点库存表里的 C 类产品挑出来，汇总成 站点 / 分类 / MSKU 一张清单",
    description=(
        "读工作目录\\C类产品 里各站点库存表的「库存监测」sheet，按「分类」筛 C 类"
        f"（分类文本含「{CATEGORY_KEYWORD}」，现网取值 `CZ / CX / CY`），"
        "只留 `MSKU` 与 `分类` 两列。\n\n"
        "站点代号取文件名前缀（`US1库存-…` → `US`），九个站点 "
        f"（{' / '.join(SITE_ORDER)}）按固定顺序接在一起；"
        "缺哪个站点只告警，不影响其余站点出结果。\n\n"
        "MSKU 为空的行直接丢掉；某个站点文件缺 sheet 或列时点名跳过，其余站点照常汇总。\n\n"
        f"**输出**:`{_OUT}`，只有一张 sheet「{OUT_SHEET}」：站点 / 分类 / MSKU。"
    ),
    icon="inventory",
    order=10,
    slots=(
        SlotSpec(
            id="input_dir",
            label="C类产品文件夹",
            kind="folder",
            required=True,
            patterns=(PATTERN,),
            placeholder=r"D:\待整理\7\C类产品",
            hint="默认工作目录下的「C类产品」；放各站点库存表（*库存-*.xlsx，含「库存监测」sheet）",
        ),
    ),
    outputs=(
        OutputSpec(
            id="result",
            label="C类产品清单",
            filename_pattern="C类产品-yyyy.mm.dd.xlsx",
            description=f"一张 sheet「{OUT_SHEET}」：站点 / 分类 / MSKU",
        ),
    ),
    stages=(
        StageSpec("locate", "查找站点库存表", 10),
        StageSpec("read", "筛 C 类产品", 65),
        StageSpec("write", "写出结果文件", 25),
    ),
    input_example={
        "slot_values": {"input_dir": r"D:\待整理\7\C类产品"},
        "files": [
            {
                "name": "US1库存-12.15（汇总）.xlsx",
                "source": "站点库存表 / 库存监测",
                "note": "站点代号 US；只读 MSKU、分类两列",
            },
            {
                "name": "EU库存-12.14.xlsx",
                "source": "站点库存表 / 库存监测",
                "note": "站点代号 EU；「分类」在第 90 列(各站点位置不同，按表头定位)",
            },
            {
                "name": "MX库存-12.14.xlsx",
                "source": "站点库存表 / 库存监测",
                "note": "一个站点一个文件；同站点多个文件会全部读入",
            },
        ],
        "note": "文件名需形如 <站点>库存-<日期>.xlsx；工具产物「C类产品-*」会被自动跳过",
    },
    output_example={
        "artifacts": [
            {
                "filename": _OUT,
                "description": "C 类产品清单",
                "sheets": [
                    {
                        "name": OUT_SHEET,
                        "columns": ["站点", "分类", "MSKU"],
                        "sample_rows": [
                            ["US", "CZ", "Procase-IPAD10TH-2Glass"],
                            ["EU", "CX", "JOTO-007-Black.nl"],
                        ],
                        "note": "站点固定顺序 US→UK→CA→EU→SA→AE→AU→JP→MX；行内顺序沿用源表，不去重",
                    }
                ],
            }
        ],
        "note": "2026-12-15 用九个站点真实库存表实跑：C 类 9,712 行，全程约 12 秒",
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    data_sources=(
        SourceSpec(
            name="库存监测",
            channel="各站点库存表",
            patterns=(PATTERN,),
            mapping={MSKU_COLUMN: MSKU_COLUMN, CATEGORY_COLUMN: CATEGORY_COLUMN},
            sheet=SHEET_NAME,
            required=True,
            export_hint=(
                "运营维护的站点库存表放进工作目录\\C类产品；文件名形如 US1库存-12.15（汇总）.xlsx，"
                f"只需保证有「{SHEET_NAME}」sheet 且表头含 {MSKU_COLUMN}、{CATEGORY_COLUMN}"
            ),
            note=(
                "只取 MSKU / 分类 两列，其余 150+ 列不读；分类含 C 算 C 类，MSKU 为空的行丢弃；"
                "缺 sheet 或列的站点点名跳过，其余站点照常出结果"
            ),
        ),
    ),
    input_folder=INPUT_FOLDER,
    primary_slot="input_dir",
    output_dir_name=INPUT_FOLDER,
    tidy_patterns=(PATTERN,),
)
