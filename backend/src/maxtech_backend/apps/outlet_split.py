"""应用: 奥特莱推荐-拆表(人工算完的结果表 → 按「分组」拆成每人一份)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.outlet_split import pipeline
from maxtech_backend.tools.outlet_split.constants import (
    GROUP_HEADER,
    OUTPUT_NAME_TEMPLATE,
    PATTERN,
    SHEET_NAME,
)

# 结果表 A-AF 的 32 列表头(仅展示用; 实际按「分组」列前面的列算, 不写死)
RESULT_COLUMNS: tuple[str, ...] = (
    "配送费",
    "产品成本",
    "海运单价",
    "SKU",
    "仓储费均值",
    "预估总仓储费，含仓储罚金",
    "270+",
    "短期历史供应天数",
    "长期历史供应天数",
    "店铺",
    "国家",
    "你的价格",
    "销售价格",
    "推荐销售价格",
    "总成本",
    "奥莱利润(原币种)",
    "清算利润(原币种)",
    "销毁利润(原币种)",
    "判断",
    "运营",
    "组别",
    "运营处理方案",
    "采购成本(原币种)",
    "前1个月单个利润",
    "前2个月单个利润",
    "前3个月单个利润",
    "前1个月利润(原币种)",
    "前2个月利润(原币种)",
    "前3个月利润(原币种)",
    "前1个月单个销量",
    "前2个月单个销量",
    "前3个月单个销量",
)

_MAPPING = {
    "分组": f"「{GROUP_HEADER}」列（AG）",
    "输出列": "A–AF（32 列结果值）",
    "文件名日期": "源文件名 奥特莱推荐--yyyy.mm.dd",
}

APP = AppSpec(
    id="outlet_split",
    name="奥特莱推荐-拆表",
    tagline=(
        "把算完的结果表按「分组」（国家-仓库）拆成一个个单表："
        "只要 A–AF 的结果值，不带公式，颜色照旧"
    ),
    description=(
        "读人工算完的结果表（`奥特莱推荐--yyyy.mm.dd.xlsx`）的 `Sheet1`，按 AG 列「分组」"
        "（取值形如 `US-昆明` / `US-深圳`）拆成多个文件：\n"
        "- 输入只认「奥特莱推荐」文件夹里**文件名日期最新**的那一份结果表，不用手选文件；\n"
        "- 每个文件只留 **A–AF** 列（分组列前面的 32 列），**只写计算结果、不带任何公式**；\n"
        "- **保留颜色**：填充色、字体、数字格式、列宽、行高、冻结窗格都照原表，"
        "连主题色一起带过去；\n"
        "- 表头照抄；文件名 `奥特莱推荐-<国家>-<日期> - <城市>.xlsx`"
        "（国家/城市取自「分组」，日期取自结果表文件名）；\n"
        "- 行序与筛选状态无关：筛选只是显示，拆的时候按整表拆，隐藏行不会丢。\n\n"
        "**注意**：工具读的是结果表**保存时的缓存值**（公式算出来的数），"
        "结果表要先用 Excel/WPS 重算并保存，否则判断、利润这些公式列会是空的。\n\n"
        "**只做拆表**：前面的「fba_inventory → 统一字段」仍在「奥特莱推荐」应用里，"
        "中间的人工步骤不并进来。"
    ),
    icon="table",
    order=8,
    slots=(
        SlotSpec(
            id="input_dir",
            label="结果表所在文件夹",
            kind="folder",
            required=False,
            patterns=(PATTERN,),
            placeholder=r"D:\待整理\7\奥特莱推荐",
            hint=(
                "默认用工作目录下的「奥特莱推荐」；目录里有多份结果表时取文件名日期最新的一份，"
                "统一字段产物与已拆出的文件不会被当成输入"
            ),
        ),
    ),
    outputs=(
        OutputSpec(
            id="split",
            label="按分组拆出的文件",
            filename_pattern=OUTPUT_NAME_TEMPLATE.replace("{country}", "{国家}")
            .replace("{date}", "{日期}")
            .replace("{city}", "{城市}"),
            description=(
                f"每个「{GROUP_HEADER}」一份：`{SHEET_NAME}` 的 A–AF 结果值（不带公式），"
                "保留颜色 / 数字格式 / 列宽 / 冻结窗格"
            ),
        ),
    ),
    stages=(
        StageSpec("scan", "打开结果表并校验", 30),
        StageSpec("split", "按「分组」拆成多个文件", 70),
    ),
    input_example={
        "slot_values": {
            "input_dir": "工作目录\\奥特莱推荐",
        },
        "files": [
            {
                "name": "奥特莱推荐--2026.12.08.xlsx",
                "source": "奥特莱推荐结果表",
                "note": "Sheet1：A–AF 计算结果 + AG「分组」；需保存过（重算后的缓存值才有数）",
            }
        ],
        "note": "把算完的结果表放进「奥特莱推荐」文件夹即可；目录里有多份时取文件名日期最新的一份",
    },
    output_example={
        "artifacts": [
            {
                "filename": "奥特莱推荐-US-2026.12.08 - 昆明.xlsx",
                "description": "US 昆明 · 58 行",
                "sheets": [
                    {
                        "name": SHEET_NAME,
                        "columns": list(RESULT_COLUMNS),
                        "sample_rows": [
                            [
                                5.93,
                                5.6962,
                                0.7970,
                                "AT-SLK-Female03-M-A01",
                                56.66,
                                4.63,
                                0,
                                0,
                                687,
                                "AVO-US",
                                "US",
                                23.99,
                                0,
                                11.99,
                                14.22,
                                -2.23,
                                -5.13,
                                -7.93,
                                "",
                                "王贤杰",
                                "深圳",
                                "",
                                0.85,
                                2.62,
                                7.48,
                                7.19,
                                2.62,
                                22.44,
                                14.37,
                                1,
                                3,
                                2,
                            ]
                        ],
                        "note": (
                            "32 列，只有值没有公式；浅橙/浅灰底纹、数字格式、列宽与冻结窗格沿用原表"
                        ),
                    }
                ],
            },
            {
                "filename": "奥特莱推荐-US-2026.12.08 - 深圳.xlsx",
                "description": "US 深圳 · 15 行",
                "sheets": [
                    {
                        "name": SHEET_NAME,
                        "columns": list(RESULT_COLUMNS),
                        "sample_rows": [],
                        "note": "同一个国家按仓库分成两份，文件名只差城市",
                    }
                ],
            },
        ],
        "note": (
            "文件名 = 奥特莱推荐-<国家>-<日期> - <城市>.xlsx；"
            "国家/城市来自「分组」(US-昆明 / US-深圳)，日期取自结果表文件名"
        ),
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    data_sources=(
        SourceSpec(
            name="奥特莱推荐结果表",
            channel="人工维护",
            patterns=(PATTERN,),
            mapping=dict(_MAPPING),
            sheet=SHEET_NAME,
            required=True,
            export_hint=(
                "把「统一字段」块粘进结果表算完后另存为 奥特莱推荐--yyyy.mm.dd.xlsx，"
                "放进工作目录\\奥特莱推荐，重算并保存后再跑"
            ),
            note=(
                f"拆分依据是「{GROUP_HEADER}」列"
                f'（AG = 国家 & "-" & 仓库，US/JP/IT/ES/AU × 昆明/深圳）；'
                "工具只读缓存值，不重算公式"
            ),
        ),
    ),
    input_folder="奥特莱推荐",
    primary_slot="input_dir",
    output_dir_name="奥特莱推荐-拆表",
    tidy_patterns=(),
)
