"""应用: 关系表(5 条来源规则 / 4 个分组 → MSKU汇总 + 各分组明细)。"""

from __future__ import annotations

from maxtech_backend.apps._catalog import relation_sources
from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, StageSpec
from maxtech_backend.tools.relation_table import pipeline
from maxtech_backend.tools.relation_table.sources import REGISTRY as _REGISTRY

_TIDY_PATTERNS = tuple(
    dict.fromkeys(pattern for source in _REGISTRY for pattern in source.patterns)
)
# 来源条数与类型数(同名不同 pattern 合并成一条),文案跟着注册表走,加来源不用再改数字
_SOURCES = len(_REGISTRY)
_KINDS = len({(source.channel, source.name) for source in _REGISTRY})
_LEADSTAR = sum(1 for source in _REGISTRY if source.channel == "领星")

APP = AppSpec(
    id="relation_table",
    name="关系表",
    tagline="把领星导出的源表合成一张统一关系表,并补全 MSKU 汇总",
    description=(
        f"把「工作目录\\关系表」里的 {_SOURCES} 条来源定义(领星 {_LEADSTAR} 条,"
        f"合并成 {_KINDS} 个分组)按文件名自动识别、清洗、去重,"
        "每个分组出一张明细表 + 一张以「店铺+站点+MSKU」为主键的最终结果表。\n\n"
        "**要求**:源表放工作目录下的「关系表」子目录即可,"
        "按文件名识别来源(`Listing*.xlsx`、`产品表现MSKU*.xlsx` 等);"
        "缺哪类来源就跳过哪类,不会报错。支持 **.xlsx / .xls / .csv**。\n\n"
        "**输出**:`relation_table-YYYY.MM.DD.xlsx`,第一张是 `MSKU汇总`"
        "(店铺&MSKU 站点&MSKU 店铺 站点 ASIN MSKU SKU SPU 品类 品牌),"
        "之后每个分组一张明细(店铺&MSKU 站点&MSKU 来源 + 8 个数据列);"
        "前两列是以 `|` 拼接的组合键,方便在 Excel 里做 VLOOKUP。"
    ),
    icon="table",
    order=1,
    slots=(
        SlotSpec(
            id="input_dir",
            label="输入目录",
            kind="folder",
            required=True,
            placeholder=r"D:\待整理\7\关系表",
            hint=f"默认是工作目录下的「关系表」子目录;源表放这里,按文件名自动识别 {_KINDS} 类来源",
        ),
    ),
    outputs=(
        OutputSpec(
            id="result",
            label="统一关系表",
            filename_pattern="relation_table-{date}.xlsx",
            description=(
                "MSKU汇总(店铺&MSKU 站点&MSKU + 8 个数据列) + "
                "各分组明细(店铺&MSKU 站点&MSKU 来源 + 8 个数据列)"
            ),
        ),
    ),
    stages=(
        StageSpec("locate", "查找输入文件", 5),
        StageSpec("read_sources", "读取各来源", 55),
        StageSpec("clean", "分组清洗去重", 15),
        StageSpec("summary", "MSKU 汇总", 15),
        StageSpec("write", "写出结果文件", 10),
    ),
    input_example={
        "slot_values": {"input_dir": r"D:\待整理\7"},
        "files": [
            {
                "name": "Listing20261123-*.xlsx",
                "source": "领星 / Listing",
                "note": "多文件全读,字段最全",
            },
            {
                "name": "*销量统计-MSKU*.xlsx",
                "source": "领星 / 销量统计",
                "note": "分表 / 分列两种",
            },
            {"name": "产品表现MSKU*.xlsx", "source": "领星 / 产品表现", "note": "含 SPU"},
            {
                "name": "fba_inventory*.xlsx",
                "source": "领星 / 库存状况报告",
                "note": "库存状况报告应用产物,手动放入",
            },
        ],
        "note": f"{_KINDS} 类来源都可选;缺哪个跳过哪个。同目录混入的无关文件不会被读",
    },
    output_example={
        "artifacts": [
            {
                "filename": "relation_table-2026.12.01.xlsx",
                "description": "MSKU汇总 + 各分组明细",
                "sheets": [
                    {
                        "name": "MSKU汇总",
                        "columns": [
                            "店铺&MSKU",
                            "站点&MSKU",
                            "店铺",
                            "站点",
                            "ASIN",
                            "MSKU",
                            "SKU",
                            "SPU",
                            "品类",
                            "品牌",
                        ],
                        "sample_rows": [
                            [
                                "ProCase-US|PC-IP15-BK",
                                "US|PC-IP15-BK",
                                "ProCase-US",
                                "US",
                                "B0CXXXX1",
                                "PC-IP15-BK",
                                "PC-IP15-BK",
                                "SPU-IP15",
                                "手机壳",
                                "ProCase",
                            ]
                        ],
                        "note": (
                            "主键 = 店铺+站点+MSKU,一个 MSKU 一行;"
                            "完整行(店铺/站点/ASIN/MSKU 齐全)整行优先,"
                            "其余列按优先级逐列补 + 按 MSKU/SKU/SPU 回查"
                        ),
                    },
                    {
                        "name": "Listing",
                        "columns": [
                            "店铺&MSKU",
                            "站点&MSKU",
                            "来源",
                            "店铺",
                            "站点",
                            "ASIN",
                            "MSKU",
                            "SKU",
                            "SPU",
                            "品类",
                            "品牌",
                        ],
                        "sample_rows": [
                            [
                                "ProCase-US|PC-IP15-BK",
                                "US|PC-IP15-BK",
                                "Listing20261123-212474.xlsx",
                                "ProCase-US",
                                "US",
                                "B0CXXXX1",
                                "PC-IP15-BK",
                                "PC-IP15-BK",
                                "SPU-IP15",
                                "手机壳",
                                "ProCase",
                            ]
                        ],
                        "note": (
                            "sheet 名即分组;前两列是 `|` 拼接的组合键(任一为空则留空),"
                            "分组内按 8 个数据列去重,「来源」记首条文件名"
                        ),
                    },
                ],
            }
        ],
        "note": (
            "sheet 顺序固定(Listing → 销量统计 → 产品表现 → 库存状况报告),"
            "缺哪个分组就不出那张 sheet"
        ),
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    data_sources=relation_sources(),
    input_folder="关系表",
    primary_slot="input_dir",
    output_dir_name="关系表",
    tidy_patterns=_TIDY_PATTERNS,
)
