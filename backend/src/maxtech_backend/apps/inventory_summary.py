"""应用: 库存表汇总(各站点「库存监测」→ 一份分站点 xlsx, 保留颜色与批注)。"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.inventory_summary import pipeline
from maxtech_backend.tools.inventory_summary.constants import (
    COLUMNS,
    EXCLUDE_OPERATORS,
    FIELD_LABELS,
    INPUT_FOLDER,
    PATTERN,
    SHEET_NAME,
    output_name,
)
from maxtech_backend.tools.inventory_summary.pipeline import run as _pipeline_run

_MAPPING: dict[str, str | None] = {
    FIELD_LABELS[column.field]: column.aliases[0] for column in COLUMNS
}

_URL = output_name()

# 空名单在契约层被 resolve_inputs 当成「未填」回填 default，用空格哨兵区分「不排除」与「恢复默认」
_NO_EXCLUSION_TOKEN = "（不排除任何运营）"
_RESTORE_DEFAULT_TOKEN = "（恢复默认名单）"


def _resolve_exclude_ops(raw: Any) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return ",".join(EXCLUDE_OPERATORS)
    text = str(raw).strip()
    if text == _NO_EXCLUSION_TOKEN:
        # 底层 parse_operators 遇空串会回落默认黑名单，传一个不可能命中的占位名实现「不排除」
        return "__NONE__"
    if text == _RESTORE_DEFAULT_TOKEN:
        return ",".join(EXCLUDE_OPERATORS)
    return text


class _InputsView(Mapping[str, Any]):
    def __init__(self, inputs: Mapping[str, Any]) -> None:
        self._inputs = inputs

    def __getitem__(self, key: str) -> Any:
        if key == "exclude_ops":
            return _resolve_exclude_ops(self._inputs.get(key))
        return self._inputs[key]

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default

    def __iter__(self):
        yield from self._inputs

    def __len__(self) -> int:
        return len(self._inputs)


class _CtxProxy:
    """只替换 ctx.inputs，其余属性/方法原样转发给真正的 RunContext。"""

    def __init__(self, ctx: Any, inputs: Mapping[str, Any]) -> None:
        self._ctx = ctx
        self.inputs = inputs

    def __getattr__(self, name: str) -> Any:
        return getattr(self._ctx, name)


def _run(ctx: Any) -> None:
    _pipeline_run(_CtxProxy(ctx, _InputsView(ctx.inputs)))


def _preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    result = dict(pipeline.preflight(inputs, shared_dirs))
    warnings = list(result.get("warnings") or [])
    raw = inputs.get("exclude_ops")
    if isinstance(raw, str) and not raw.strip():
        warnings.append(
            "「排除的运营」当前为空白：接口直传空白会按默认名单排除；"
            "如需不排除任何人，请填入「（不排除任何运营）」（或恢复默认请填「（恢复默认名单）」）"
        )
        result["warnings"] = warnings
    return result


APP = AppSpec(
    id="inventory_summary",
    name="库存表汇总",
    tagline="各站点库存表按「库存监测」汇总，另有一张全部站点的「合并」表，黄/红标记与批注原样保留",
    description=(
        "读每个站点库存文件里的「库存监测」sheet，取 11 列汇总成一份 xlsx："
        "第一张「合并」sheet 放全部站点"
        "（多一列「站点」），后面每个站点再各一张 sheet。\n\n"
        "**颜色与批注不是重新上色，而是逐格从源表复制**：MSKU 列的黄/红标记、fulfillable 列的底色、"
        "数字格式和单元格批注都会原样带到产物里（「合并」表同样保留）。\n\n"
        "运营栏为「毛烨程 / 冯馨瑶 / 陈慧玲」以及「停售 / 不在售 / 暂停」的行不进汇总表"
        "（其它品牌与停售品）；名单可以在「排除的运营」槽位直接改。"
    ),
    icon="inventory",
    order=6,
    slots=(
        SlotSpec(
            id="input_dir",
            label="库存表所在文件夹",
            kind="folder",
            required=True,
            patterns=(PATTERN,),
            placeholder=r"D:\待整理\7\库存表汇总",
            hint="默认工作目录下的「库存表汇总」；文件名形如 US1库存-12.7.xlsx / JP库存-12.1.xlsx",
        ),
        SlotSpec(
            id="exclude_ops",
            label="排除的运营",
            kind="text",
            required=False,
            default=",".join(EXCLUDE_OPERATORS),
            hint=(
                "逗号分隔；运营栏是这些值时不进汇总表。不想排除任何人请填「（不排除任何运营）」；"
                "留空/清空会按网页默认名单回填"
            ),
        ),
    ),
    outputs=(
        OutputSpec(
            id="summary",
            label="库存表汇总",
            filename_pattern="库存表汇总-yyyy年m月d日.xlsx",
            description=(
                "第一张「合并」sheet：全部站点合为一张表，12 列（多一列「站点」，表头统一）；"
                "之后是站点 sheet，顺序 US / JP / AE / SA / MX（其余站点按字母序），各 11 列。"
                "全部保留源表填充色、数字格式与批注，表头加粗居中并带自动筛选"
            ),
        ),
    ),
    stages=(
        StageSpec("read", "读取各站点「库存监测」", 70),
        StageSpec("write", "汇总并保留颜色", 30),
    ),
    input_example={
        "slot_values": {
            "input_dir": r"D:\待整理\7\库存表汇总",
            "exclude_ops": ",".join(EXCLUDE_OPERATORS),
        },
        "files": [
            {
                "name": "US1库存-12.7（汇总）.xlsx",
                "source": "站点库存表",
                "note": "只读「库存监测」sheet；US 表头是 (Child) ASIN / 7d销量日均销量",
            },
            {
                "name": "JP库存-12.1.xlsx",
                "source": "站点库存表",
                "note": "JP 表头是 产品编号 / 1d销量",
            },
            {
                "name": "AE库存-12.7.xlsx",
                "source": "站点库存表",
                "note": "一个站点一个文件；同站点多个文件会按文件名顺序追加",
            },
        ],
        "note": "文件名需形如 <站点>库存-<日期>.xlsx；工具产物「库存表汇总-*」会被自动跳过",
    },
    output_example={
        "artifacts": [
            {
                "filename": _URL,
                "description": "「合并」sheet + 各站点 sheet，保留颜色与批注",
                "sheets": [
                    {
                        "name": "合并",
                        "columns": [
                            "站点",
                            "ASIN",
                            "品类",
                            "产品编码",
                            "SKU",
                            "MSKU",
                            "fulfillable",
                            "30d销量",
                            "7d日均销量",
                            "加权日均销量",
                            "1d日销量",
                            "运营",
                        ],
                        "sample_rows": [
                            [
                                "US",
                                "B0BDKJFRX4",
                                "3C03-保护膜",
                                "Procase-IPAD10TH-2Glass",
                                "Procase-IPAD10TH-2Glass",
                                "Procase-IPAD10TH-2Glass",
                                103608,
                                38133,
                                1879.71,
                                1575.41,
                                1473,
                                "姜敏敏",
                            ],
                        ],
                        "note": (
                            "全部站点按 US→JP→AE→SA→MX 顺序接在一起，表头统一；"
                            "黄/红标记与批注同样保留"
                        ),
                    },
                    {
                        "name": "US",
                        "columns": [
                            "(Child) ASIN",
                            "品类",
                            "产品编码",
                            "SKU",
                            "MSKU",
                            "fulfillable",
                            "30d销量",
                            "7d销量日均销量",
                            "加权日均销量",
                            "1d日销量",
                            "运营",
                        ],
                        "sample_rows": [
                            [
                                "B0BDKJFRX4",
                                "3C03-保护膜",
                                "Procase-IPAD10TH-2Glass",
                                "Procase-IPAD10TH-2Glass",
                                "Procase-IPAD10TH-2Glass",
                                103608,
                                38133,
                                1879.71,
                                1575.41,
                                1473,
                                "姜敏敏",
                            ],
                        ],
                        "note": "E 列（MSKU）保留源表黄/红标记；F 列保留 fulfillable 底色",
                    },
                    {
                        "name": "JP",
                        "columns": [
                            "(Child)ASIN",
                            "品类",
                            "产品编号",
                            "SKU",
                            "MSKU",
                            "fulfillable",
                            "30d销量",
                            "7d日均销量",
                            "加权日均销量",
                            "1d销量",
                            "运营",
                        ],
                        "sample_rows": [
                            [
                                "B00LBK7OSY",
                                "3C17-水上运动",
                                "JOTO-007-Black.nl",
                                "JOTO-007-Black.nl",
                                "JOTO-007-Black.nl",
                                1263,
                                1660,
                                74.43,
                                64.88,
                                109,
                                "魏盈川",
                            ],
                        ],
                        "note": "表头取源表原文，各站点允许不同",
                    },
                ],
            }
        ],
        "note": (
            "参考产物：D:\\Download\\库存表处理-2026年12月7日.xlsx"
            "（本工具 2026-12-08 实跑逐格比对一致）"
        ),
    },
    run=_run,
    preflight=_preflight,
    data_sources=(
        SourceSpec(
            name="库存监测",
            channel="各站点库存表",
            patterns=(PATTERN,),
            mapping=dict(_MAPPING),
            sheet=SHEET_NAME,
            required=True,
            export_hint=(
                "运营/仓管维护的站点库存表放进工作目录\\库存表汇总；只需保证每个文件有「库存监测」sheet，"
                "表头含 ASIN、品类、产品编码、SKU、MSKU、fulfillable、30d销量、7d日均销量、"
                "加权日均销量、1d日销量、运营"
            ),
            note=(
                "列按表头别名定位（产品编码/产品编号、fulfillable/T_fulfillable、7d日均销量/7d销量日均销量、"
                "1d日销量/1d销量）；缺列会留空并告警，缺 MSKU/运营 直接报错"
            ),
        ),
    ),
    input_folder=INPUT_FOLDER,
    primary_slot="input_dir",
    output_dir_name="库存表汇总",
    tidy_patterns=(PATTERN,),
)
