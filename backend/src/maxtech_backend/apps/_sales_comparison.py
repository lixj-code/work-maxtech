"""销量对比两个应用（积加 / 领星）的公共声明骨架。

本模块以下划线开头，注册表不会把它当成一个应用；两个入口模块只传入各自的
数据来源口径（``SalesProfile``）：

- ``sales_comparison_jijia.py``     → 积加「销售表现」
- ``sales_comparison_lingxing.py``  → 领星「产品表现」

除数据来源相关的名称、文件 pattern、导出提示、来源说明与示例文件名外，
槽位、输出、阶段、页面说明全部由 :func:`build_app` 从同一份模板派生，
保证两边结果表结构与页面行为完全一致。
"""

from __future__ import annotations

from functools import partial
from typing import Any

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.sales_comparison import pipeline
from maxtech_backend.tools.sales_comparison.adapters import SalesProfile
from maxtech_backend.tools.sales_comparison.constants import (
    DUMP_NAME,
    RELATION_PATTERN,
    RESULT_NAME,
)

_RELATION_MAPPING = {
    "国家": "国家",
    "MSKU": "MSKU",
    "SKU": "SKU",
    "SPU": "SPU",
    "产品类目": "产品类目",
    "运营": "运营",
    "组别": "组别",
}

_RELATION_NOTE = (
    "不要放 relation_table-*.xlsx：那是另一个 schema（无 国家 / 产品类目 / 运营 / 组别），"
    "销量对比读不到；只保留前 15 列（A~O）；X月运营/X月组别统一改名为 运营/组别；"
    "含「昆明」的列被排除"
)

_JIJIA_MAPPING = {
    "日期": "日期",
    "国家": "国家",
    "MSKU": "MSKU",
    "SKU": "SKU",
    "SPU": "SPU",
    "品类": "品类",
    "销售负责人": "销售负责人",
    "销量": "销量",
    "销售额": "销售额",
    "广告花费": "广告花费",
    "销售净毛利": "销售净毛利",
    "小类排名": "小类排名",
    "组别": None,
}

_LINGXING_MAPPING = {
    "日期": "日期",
    "国家": "国家",
    "MSKU": "MSKU",
    "SKU": "SKU",
    "SPU": "SPU",
    "品类": "一级分类",
    "销售负责人": "负责人",
    "销量": "销量",
    "销售额": "销售额",
    "广告花费": "广告花费",
    "销售净毛利": "订单毛利润",
    "小类排名": "小类排名",
    "组别": None,
}

# 每个来源独有的差异项：其余文案/结构都由 build_app 的共享模板生成。
_SOURCE_META: dict[str, dict[str, Any]] = {
    "jijia": {
        "app_id": "sales_comparison_jijia",
        "name": "销量对比-积加",
        "title": "积加「销售表现」",
        "mapping": _JIJIA_MAPPING,
        "export_hint": (
            "积加 → 销售 → 销售表现 → MSKU 维度 → 按月导出 → 按 4 个周期分别导出，"
            "文件名须含「销售表现」和「MSKU」"
        ),
        "note": (
            "通常 4 个文件 = 4 个周期；SKU/SPU/品类/销售负责人/组别由关系表匹配回填，"
            "原始列会被覆盖；运行时要求恰好 4 个周期。多个日期区间会合并为一个完整周期，"
            "非最新行的「小类排名」清空"
        ),
        "extra_description": "",
        "example_files": [
            ("销售表现MSKU-2026.11.30~12.06.xlsx", "周期 1/4"),
            ("销售表现MSKU-2026.11.23~11.29.xlsx", "周期 2/4"),
            ("销售表现MSKU-2025.11.30~12.06.xlsx", "周期 3/4"),
            ("销售表现MSKU-2025.11.23~11.29.xlsx", "周期 4/4"),
        ],
        "sample_dump_row": [
            "销售表现MSKU-2025.11.03~11.09.xlsx",
            "2025-11-03~11-09",
            "2025-11-03~11-09",
            "US",
            "PC-IP15-BK",
            "PC-IP15-BK",
            "SPU-IP15",
            "",
            "保留",
        ],
    },
    "lingxing": {
        "app_id": "sales_comparison_lingxing",
        "name": "销量对比-领星",
        "title": "领星「产品表现」",
        "mapping": _LINGXING_MAPPING,
        "export_hint": (
            "领星 → 销售 → 产品表现 → MSKU 维度 → 全站点 CNY → 按 4 个周期分别导出，"
            "文件名须含「产品表现」和「MSKU」"
        ),
        "note": (
            "通常 4 个文件 = 4 个周期；利润取「订单毛利润」（不是仅含已结算的结算毛利），"
            "广告花费取负、国家中文转站点代码；SKU/SPU/品类/销售负责人/组别由关系表匹配回填，"
            "原始列会被覆盖；运行时要求恰好 4 个周期；周期取文件名日期区间（跨月保留完整起止），"
            "非最新行的「小类排名」清空；文件名解析不到区间时回退 Excel 内部日期列。"
            "2025 历史缺小类排名/广告花费，同比只能看销量/销额/利润"
        ),
        "extra_description": (
            "口径：销售额用「销售额」不扣退款；利润用「订单毛利润」；广告花费取负后算广告占比；"
            "国家中文名转站点代码；小类排名取「小类目名：排名」里冒号后的数字。\n\n"
            "**注意历史数据**：领星 2025 的导出没有小类排名和广告花费，所以「同比」的排名变化"
            "与广告占比没有可比基准。\n\n"
            "**周期口径**：按月导出时，Excel 内部「日期」列只有月份标签（同月多个窗口会塌缩），"
            "因此周期一律取文件名里的日期区间"
            "（如「产品表现 MSKU 月 2025.12.06-2025.12.12 全站.xlsx」"
            "→ 2025-12-06~2025-12-12），跨月窗口保留完整起止；小类排名仍只保留最新月份。\n\n"
        ),
        "example_files": [
            ("产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx", "周期 1/4"),
            ("产品表现 MSKU 月 2026.11.23-2026.11.29 全站.xlsx", "周期 2/4"),
            ("产品表现 MSKU 月 2025.11.30-2025.12.06 全站.xlsx", "周期 3/4"),
            ("产品表现 MSKU 月 2025.11.23-2025.11.29 全站.xlsx", "周期 4/4"),
        ],
        "sample_dump_row": [
            "产品表现 MSKU 月 2026.11.30-2026.12.06 全站.xlsx",
            "2026-11~2026-12",
            "2026-11~2026-12",
            "US",
            "PC-IP15-BK",
            "PC-IP15-BK",
            "SPU-IP15",
            "",
            "保留",
        ],
    },
}


def build_app(profile: SalesProfile) -> AppSpec:
    """按数据来源 profile 生成对应的销量对比 AppSpec。"""
    meta = _SOURCE_META[profile.key]
    app_id = str(meta["app_id"])
    name = str(meta["name"])
    title = str(meta["title"])
    extra_description = str(meta["extra_description"])

    description = (
        f"读人工维护的「关系表-*.xlsx」（sheet「关系表」）与目录里全部「{profile.pattern}」"
        f"（{title}，sheet「{profile.sheet}」），"
        "按「站点&MSKU→SKU→SPU→产品类目」「站点&SKU→运营→组别」匹配，"
        "删除运营未匹配/为 0/SPU 未匹配的行。\n\n"
        f"{extra_description}"
        "输出 6 个 sheet：深圳与其他各一份「重点关注_环比」「重点关注_同比」「辅助表」。\n\n"
        "**关系表必须人工维护**：不是「关系表」应用生成的 relation_table-*.xlsx"
        "（那个 schema 没有 国家 / 产品类目 / 运营 / 组别，销量对比读不到）。"
        "支持 .xlsx / .xls / .csv，csv 会按唯一工作表读入。"
    )

    example_files = [
        {
            "name": "关系表-2026.11.30 - 终.xlsx",
            "source": "人工关系表",
            "note": "sheet「关系表」，目录里唯一一份",
        },
        *(
            {"name": filename, "source": profile.label, "note": note}
            for filename, note in meta["example_files"]
        ),
    ]

    return AppSpec(
        id=app_id,
        name=name,
        tagline=f"4 个周期的{profile.label}按关系表补全维度，算出环比、同比和重点关注",
        description=description,
        icon="compare",
        order=2,
        slots=(
            SlotSpec(
                id="input_dir",
                label="数据文件夹",
                kind="folder",
                required=True,
                accept=(".xlsx", ".xls", ".csv"),
                patterns=(RELATION_PATTERN, profile.pattern),
                placeholder=r"D:\待整理\7\销量对比",
                hint=(
                    "只读这个目录；放恰好一份「关系表-*.xlsx」，再放 4 个周期文件："
                    f"{profile.pattern}（{profile.label}）"
                ),
            ),
        ),
        outputs=(
            OutputSpec(
                id="result",
                label="对比结果",
                filename_pattern=RESULT_NAME,
                description=(
                    "6 个 sheet：深圳-重点关注_环比、深圳-重点关注_同比、深圳-辅助表、"
                    "其他-重点关注_环比、其他-重点关注_同比、其他-辅助表"
                ),
            ),
            OutputSpec(
                id="matched",
                label="匹配明细",
                filename_pattern=DUMP_NAME,
                kind="dump",
                description=(
                    "sheet「匹配明细」；追加 匹配SKU/匹配SPU/匹配产品类目/匹配运营/匹配组别/"
                    "删除原因/状态/来源文件；每次运行都生成"
                ),
            ),
        ),
        stages=(
            StageSpec("locate", "查找输入文件", 3),
            StageSpec("relation", "读取关系表", 12),
            StageSpec("sales", f"读取{profile.label}", 45),
            StageSpec("compare", "对比计算", 25),
            StageSpec("write", "写出结果文件", 15),
        ),
        input_example={
            "slot_values": {"input_dir": r"D:\待整理\7\销量对比"},
            "files": example_files,
            "note": (f"文件全部放进数据文件夹；4 个周期文件按 {profile.pattern} 命名，关系表不变"),
        },
        output_example={
            "artifacts": [
                {
                    "filename": RESULT_NAME,
                    "description": "6 个 sheet：深圳/其他 × 重点关注_环比/重点关注_同比/辅助表",
                    "sheets": [
                        {
                            "name": "深圳-重点关注_环比",
                            "columns": [
                                "产品线_",
                                "SPU_",
                                "站点_",
                                "运营_",
                                "判断_销额下降重点关注",
                                "销量_环比数值变化",
                            ],
                            "sample_rows": [["手机壳", "SPU-IP15", "US", "张三", "重点关注", -320]],
                            "note": "销额下降且降幅超过站点均值的行标「重点关注」",
                        },
                        {
                            "name": "深圳-重点关注_同比",
                            "columns": ["同环比表，按同比周期判定"],
                            "sample_rows": [],
                            "note": "同比表没有销量判定条件，销额/利润单独判定",
                        },
                        {
                            "name": "深圳-辅助表",
                            "columns": [
                                "站点_",
                                "SPU_",
                                "产品线_",
                                "运营_",
                                "销量_当前周期",
                                "…",
                            ],
                            "sample_rows": [],
                            "note": "实际共 52 列，此处为列示例；辅助表是全量指标底表",
                        },
                        {
                            "name": "其他-重点关注_环比",
                            "columns": ["同深圳，组别非深圳的行"],
                            "sample_rows": [],
                            "note": "含组别为空的行",
                        },
                        {
                            "name": "其他-重点关注_同比",
                            "columns": ["同深圳，组别非深圳的行"],
                            "sample_rows": [],
                            "note": "含组别为空的行",
                        },
                        {
                            "name": "其他-辅助表",
                            "columns": ["同深圳辅助表"],
                            "sample_rows": [],
                            "note": "共 52 列",
                        },
                    ],
                },
                {
                    "filename": DUMP_NAME,
                    "description": "逐行核对匹配与删除原因",
                    "sheets": [
                        {
                            "name": "匹配明细",
                            "columns": [
                                "来源文件",
                                "日期",
                                "日期_处理后",
                                "国家",
                                "MSKU",
                                "匹配SKU",
                                "匹配SPU",
                                "删除原因",
                                "状态",
                            ],
                            "sample_rows": [meta["sample_dump_row"]],
                            "note": "每次运行都生成，不需要额外开关",
                        }
                    ],
                },
            ],
            "note": "结果 sheet 数固定为 6；匹配明细每次运行都生成",
        },
        run=partial(pipeline.run, profile=profile),
        preflight=partial(pipeline.preflight, profile=profile),
        data_sources=(
            SourceSpec(
                name="关系表",
                channel="上游人工表",
                patterns=(RELATION_PATTERN,),
                mapping=dict(_RELATION_MAPPING),
                sheet="关系表",
                latest=True,
                required=True,
                export_hint=(
                    "人工维护的关系表（含 国家 / MSKU / SKU / SPU / 产品类目 / 运营 / 组别），"
                    "放到工作目录\\销量对比；目录里只能放一份，多份会报错"
                ),
                note=_RELATION_NOTE,
            ),
            SourceSpec(
                name=profile.label,
                channel=profile.channel,
                patterns=(profile.pattern,),
                mapping=dict(meta["mapping"]),
                sheet=profile.sheet,
                latest=False,
                required=True,
                export_hint=str(meta["export_hint"]),
                note=str(meta["note"]),
            ),
        ),
        input_folder="销量对比",
        primary_slot="input_dir",
        output_dir_name="销量对比",
        tidy_patterns=(RELATION_PATTERN, profile.pattern),
    )
