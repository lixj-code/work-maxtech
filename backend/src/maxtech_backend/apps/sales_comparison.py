"""应用: 销量对比(积加销售表现 / 领星产品表现 + 人工关系表)。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.sales_comparison import pipeline
from maxtech_backend.tools.sales_comparison.adapters import (
    JIJIA,
    LINGXING,
    PROFILES,
    SalesProfile,
)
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

_SAMPLE_DUMP_ROW = [
    "销售表现MSKU-2025.11.03~11.09.xlsx",
    "2025-11-03~11-09",
    "2025-11-03~11-09",
    "US",
    "PC-IP15-BK",
    "PC-IP15-BK",
    "SPU-IP15",
    "",
    "保留",
]


def _profile(inputs: Mapping[str, Any]) -> SalesProfile:
    source = inputs.get("source") or JIJIA.key
    try:
        return PROFILES[str(source)]
    except KeyError:
        choices = " / ".join(PROFILES)
        raise ValueError(f"未知数据来源: {source}（可选: {choices}）") from None


def _run(ctx: Any) -> None:
    pipeline.run(ctx, profile=_profile(ctx.inputs))


def _preflight(
    inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()
) -> dict[str, Any]:
    return pipeline.preflight(inputs, shared_dirs, profile=_profile(inputs))


APP = AppSpec(
    id="sales_comparison",
    name="销量对比",
    tagline="4 个周期的销售表现或产品表现按关系表补全维度，算出环比、同比和重点关注",
    description=(
        "读人工维护的「关系表-*.xlsx」（sheet「关系表」）和 4 个周期的销售数据，"
        "按「站点&MSKU→SKU→SPU→产品类目」「站点&SKU→运营→组别」匹配，"
        "删除运营未匹配/为 0/SPU 未匹配的行。\n\n"
        "用「数据来源」选择积加「销售表现」（`*销售表现*MSKU*.xlsx`，sheet「按月导出」）"
        "或领星「产品表现」（`产品表现*MSKU*.xlsx`，sheet1）。"
        "两套来源使用同一套匹配、清洗和对比算法。\n\n"
        "输出 6 个 sheet：深圳与其他各一份「重点关注_环比」「重点关注_同比」「辅助表」。\n\n"
        "**关系表必须人工维护**：不是「关系表」应用生成的 relation_table-*.xlsx。"
        "支持 .xlsx / .xls / .csv，csv 会按唯一工作表读入。"
    ),
    icon="compare",
    order=2,
    slots=(
        SlotSpec(
            id="input_dir",
            label="数据文件夹",
            kind="folder",
            required=True,
            accept=(".xlsx", ".xls", ".csv"),
            patterns=(RELATION_PATTERN, JIJIA.pattern, LINGXING.pattern),
            placeholder=r"D:\待整理\7\销量对比",
            hint=(
                "只读这个目录；放恰好一份「关系表-*.xlsx」，再按数据来源放 4 个周期文件："
                f"积加 {JIJIA.pattern} 或领星 {LINGXING.pattern}"
            ),
        ),
        SlotSpec(
            id="source",
            label="数据来源",
            kind="select",
            required=True,
            default=JIJIA.key,
            options=(JIJIA.key, LINGXING.key),
            hint="jijia=积加「销售表现」，lingxing=领星「产品表现」",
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
        StageSpec("sales", "读取销售文件", 45),
        StageSpec("compare", "对比计算", 25),
        StageSpec("write", "写出结果文件", 15),
    ),
    input_example={
        "slot_values": {
            "input_dir": r"D:\待整理\7\销量对比",
            "source": "jijia",
        },
        "files": [
            {
                "name": "关系表-2026.11.30 - 终.xlsx",
                "source": "人工关系表",
                "note": "sheet「关系表」，目录里唯一一份",
            },
            {
                "name": "销售表现MSKU-2026.11.30~12.06.xlsx",
                "source": "积加 / 销售表现",
                "note": "周期 1/4；选择 jijia 时读取",
            },
            {
                "name": "销售表现MSKU-2026.11.23~11.29.xlsx",
                "source": "积加 / 销售表现",
                "note": "周期 2/4",
            },
            {
                "name": "销售表现MSKU-2025.11.30~12.06.xlsx",
                "source": "积加 / 销售表现",
                "note": "周期 3/4",
            },
            {
                "name": "销售表现MSKU-2025.11.23~11.29.xlsx",
                "source": "积加 / 销售表现",
                "note": "周期 4/4",
            },
        ],
        "note": (
            "文件全部放进数据文件夹；选择 lingxing 时，将 4 个周期文件换成"
            "「产品表现*MSKU*.xlsx」，关系表不变"
        ),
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
                        "sample_rows": [
                            ["手机壳", "SPU-IP15", "US", "张三", "重点关注", -320]
                        ],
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
                        "sample_rows": [_SAMPLE_DUMP_ROW],
                        "note": "每次运行都生成，不需要额外开关",
                    }
                ],
            },
        ],
        "note": "结果 sheet 数固定为 6；匹配明细每次运行都生成",
    },
    run=_run,
    preflight=_preflight,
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
            name=JIJIA.label,
            channel=JIJIA.channel,
            patterns=(JIJIA.pattern,),
            mapping=dict(_JIJIA_MAPPING),
            sheet=JIJIA.sheet,
            latest=False,
            required=False,
            export_hint=(
                "积加 → 销售 → 销售表现 → MSKU 维度 → 按月导出 → 按 4 个周期分别导出，"
                "文件名须含「销售表现」和「MSKU」"
            ),
            note=(
                "选择 source=jijia 时读取；通常 4 个文件 = 4 个周期；"
                "SKU/SPU/品类/销售负责人/组别由关系表匹配回填，原始列会被覆盖；"
                "多个日期区间会合并为一个完整周期，非最新行的「小类排名」清空"
            ),
        ),
        SourceSpec(
            name=LINGXING.label,
            channel=LINGXING.channel,
            patterns=(LINGXING.pattern,),
            mapping=dict(_LINGXING_MAPPING),
            sheet=LINGXING.sheet,
            latest=False,
            required=False,
            export_hint=(
                "领星 → 销售 → 产品表现 → MSKU 维度 → 全站点 CNY → 按 4 个周期分别导出，"
                "文件名须含「产品表现」和「MSKU」"
            ),
            note=(
                "选择 source=lingxing 时读取；利润取「订单毛利润」，广告花费取负、"
                "国家中文转站点代码；周期优先取文件名日期区间，解析不到时回退 Excel 日期列；"
                "2025 历史数据缺小类排名/广告花费，同比只能看销量/销额/利润"
            ),
        ),
    ),
    input_folder="销量对比",
    primary_slot="input_dir",
    output_dir_name="销量对比",
    tidy_patterns=(RELATION_PATTERN, JIJIA.pattern, LINGXING.pattern),
)
