"""应用: 奥特莱推荐(第一步: 各站点 fba_inventory 统一字段 + 只留 Create Outlet deal)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.outlet_recommendation import pipeline
from maxtech_backend.tools.outlet_recommendation.constants import (
    DICT_SHEET,
    FILTER_VALUE,
    OUTPUT_COLS,
    OUTPUT_NAME,
    PATTERN,
    SOURCE_COLS,
)

_MAPPING: dict[str, str] = {col: col for col in SOURCE_COLS}  # 派生列不来自源文件

APP = AppSpec(
    id="outlet_recommendation",
    name="奥特莱推荐",
    tagline=(
        "各站点 fba_inventory 只取结果表要用的 20 列（前 3 列店铺/国家/国家&sku），"
        "只留 Create Outlet deal"
    ),
    description=(
        "读工作目录「奥特莱推荐」里各站点的库存状况报告合并产物"
        "（`fba_inventory <站点> <日期>.xlsx`），"
        "按结果表的口径取数：\n"
        f"- 只输出结果表要用的 {len(OUTPUT_COLS)} 列"
        "（snapshot-date / sku / fnsku / asin / currency、"
        "270+ 的 4 个库龄明细、recommended-action、预估总仓储费、"
        "你的价格 / 销售价格 / 推荐销售价格、"
        "短期 / 长期历史供应天数）；\n"
        "- 前 3 列是字典里的派生列 `国家&sku` / `店铺` / `国家`"
        "（店铺、国家从 `文件名` 提取，和结果表公式同算法）；\n"
        f"- 只保留 `{FILTER_VALUE}` 的行，其他 recommended-action 的行丢弃；\n"
        "- 列序照字段字典：`文件名` 第 4 列、`sku` 第 6 列"
        "（粘贴时从 `文件名` 那一列对齐结果表 `AF`）；\n"
        "- 站点缺的列留空；同义列自动归一"
        "（AU/JP 的 `inv-age-365-plus-days` 兼容清单里的 356 写法）。\n\n"
        "**本轮只做第一步**：输出可粘贴的 fba_inventory 块；粘回结果表算结果、按规则拆表后续再接。"
    ),
    icon="inventory",
    order=7,
    slots=(
        SlotSpec(
            id="input_dir",
            label="fba_inventory 所在文件夹",
            kind="folder",
            required=True,
            accept=(".xlsx",),
            patterns=(PATTERN,),
            alternatives=(),
            placeholder="工作目录\\奥特莱推荐",
            hint=(
                "默认读工作目录下的「奥特莱推荐」；里面放各站点的 fba_inventory <站点> <日期>.xlsx"
            ),
        ),
    ),
    outputs=(
        OutputSpec(
            id="unified",
            label="统一字段数据",
            filename_pattern=OUTPUT_NAME,
            description=(
                "第一张「全部站点」= 各站点汇总成一份，整块粘进结果表即可；"
                "后面每站点一张分表便于核对，"
                f"另有「{DICT_SHEET}」（结果列→原始列名→各站点实际列名，"
                "20 行含国家&sku / 店铺 / 国家三个派生列）；"
                f"共 {len(OUTPUT_COLS)} 列，只含 {FILTER_VALUE}"
            ),
        ),
    ),
    stages=(StageSpec("normalize", "取数并筛行", 100),),
    input_example={
        "slot_values": {"input_dir": "工作目录\\奥特莱推荐"},
        "files": [
            {
                "name": "fba_inventory US 2026-12-08.xlsx",
                "source": "库存状况报告合并表",
                "note": "15,324 行 → 保留 79 行",
            },
            {
                "name": "fba_inventory ES 2026-12-08.xlsx",
                "source": "库存状况报告合并表",
                "note": "8,378 行 → 保留 34 行",
            },
            {
                "name": "fba_inventory JP 2026-12-08.xlsx",
                "source": "库存状况报告合并表",
                "note": "4,474 行 → 保留 55 行；库龄只有 inv-age-365-plus-days",
            },
            {
                "name": "fba_inventory AU 2026-12-08.xlsx",
                "source": "库存状况报告合并表",
                "note": "6,947 行 → 保留 205 行",
            },
        ],
        "note": f"站点/日期从文件名解析；只保留 recommended-action = {FILTER_VALUE} 的行",
    },
    output_example={
        "artifacts": [
            {
                "filename": OUTPUT_NAME,
                "description": "各站点统一字段数据 + 字段字典",
                "sheets": [
                    {
                        "name": "全部站点",
                        "columns": OUTPUT_COLS,
                        "sample_rows": [
                            [
                                "US|SX-AT-SLK-Female03-M-A01",
                                "AVO-US",
                                "US",
                                "AVO-US-NA_库存状况报告_…txt",
                                "2026-12-07",
                                "SX-AT-SLK-Female03-M-A01",
                                "X003X32573",
                                "B0CDPRRSNZ",
                                "USD",
                                0,
                                0,
                                0,
                                0,
                                "Create Outlet deal",
                                4.63,
                                23.99,
                                0,
                                11.99,
                                0,
                                687,
                            ]
                        ],
                        "note": (
                            "20 列，顺序同字段字典：前 3 列 国家&sku/店铺/国家，"
                            "第 4 列起才是源字段；粘贴时从「文件名」列对齐 AF；"
                            "AU/JP 的 366-455、456-plus 留空，365-plus 有值"
                        ),
                    },
                    {
                        "name": DICT_SHEET,
                        "columns": ["结果列", "原始列名", "US", "ES", "IT", "JP", "AU", "备注"],
                        "sample_rows": [
                            [
                                "270+",
                                "inv-age-365-plus-days",
                                "",
                                "",
                                "",
                                "inv-age-365-plus-days",
                                "inv-age-365-plus-days",
                                "AU/JP 的实际列名（「365 天以上」合并列）",
                            ],
                        ],
                        "note": "与用户给的字段清单同序：结果列 → 原始列名 → 各站点实际列名",
                    },
                ],
            }
        ],
        "note": (
            "其余 recommended-action 的行已丢弃；站点缺的列（AU 的推荐售价、短期/长期供应天数）留空"
        ),
    },
    run=pipeline.run,
    preflight=pipeline.preflight,
    data_sources=(
        SourceSpec(
            name="库存状况报告合并表",
            channel="亚马逊后台",
            patterns=(PATTERN,),
            mapping=dict(_MAPPING),
            sheet="",
            latest=False,
            required=True,
            export_hint=(
                "先跑「亚马逊原报告-合并 → 库存状况报告」得到 fba_inventory <站点> <日期>.xlsx，"
                "放进工作目录\\奥特莱推荐"
            ),
            note=(
                "各站点列数不同（US 102 / ES·IT 94 / JP 88 / AU 72），"
                "工具只取结果表要用的列并重排；"
                f"只保留 recommended-action = {FILTER_VALUE} 的行"
            ),
        ),
    ),
    input_folder="奥特莱推荐",
    primary_slot="input_dir",
    output_dir_name="奥特莱推荐",
    # 输入是「库存状况报告」的产物, 归位由上一个应用负责
    tidy_patterns=(),
)
