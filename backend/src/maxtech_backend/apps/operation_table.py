"""应用: 运营表(导出产品 / 仓库物料库存明细 / Listing → 按声明取列出三张表)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, SourceSpec, StageSpec
from maxtech_backend.tools.operation_table import pipeline
from maxtech_backend.tools.operation_table.constants import (
    INPUT_FOLDER,
    PATTERNS,
    SOURCES,
    output_name,
)

_OUT = output_name()
_SHEETS = " · ".join(
    f"「{source.out_sheet}」({' '.join(column.name for column in source.columns)})"
    for source in SOURCES
)

_EXPORT_HINTS = {
    "导出产品-按SKU": "领星 → 产品管理 → 导出产品(按 SKU)",
    "仓库物料库存明细": "仓库导出的「仓库物料库存明细」月表",
    "Listing": "领星 → 销售 → Listing → 导出(按站点,一站一个文件)",
}


def _mapping(source) -> dict[str, str | None]:
    return {column.name: column.src for column in source.columns}


def _preflight(inputs: dict, shared_dirs: tuple[str, ...] = ()) -> dict:
    """包装底层 preflight: 三组源文件至少找到一组即可运行, 缺组降级为 warning。

    底层 run 支持「缺哪组就少出哪张 sheet, 只告警不失败」, 但 pipeline.preflight
    在缺任意一组时返回 ok=False, 会挡住网页「开始处理」。这里只对齐预检结论,
    不改 tools/ 业务代码; 三组全缺时仍然 ok=False。
    """
    result = dict(pipeline.preflight(inputs, shared_dirs))
    sources = result.get("sources") or []
    found_count = sum(1 for row in sources if row.get("file_count"))
    if result.get("ok") or found_count == 0:
        return result

    missing_labels = [
        label
        for row in sources
        if not row.get("file_count")
        for label in (f"{row.get('name')}({row.get('sheet') or '首张 sheet'})",)
    ]
    result["ok"] = True
    for check in result.get("checks") or []:
        check["ok"] = True
        check["level"] = "warning"
        check["message"] = (
            f"{check.get('message', '')}（至少找到一组源文件，可运行；缺失组对应 sheet 不生成）"
        )
    result["ready_count"] = found_count
    result["warnings"] = list(result.get("warnings") or []) + [
        "部分源文件缺失，将只生成已找到来源对应的 sheet：" + "、".join(missing_labels)
    ]
    return result


APP = AppSpec(
    id="operation_table",
    name="运营表",
    tagline="把导出产品、仓库物料库存明细、Listing 按需取列，摊成三张能直接 VLOOKUP 的表",
    description=(
        f"读工作目录\\运营表 里的三组导出文件，各自只取声明的列：\n\n"
        f"- 导出产品-按SKU*.xlsx · sheet「产品」→ *SKU + 采购成本(CNY)，出「产品成本」\n"
        f"- *仓库物料库存明细*.xlsx · sheet「库存报表」(第 4 行表头)→ "
        f"SKU + 产品重量(KG)，出「产品重量」\n"
        f"- Listing*.xlsx(一站一个文件，全部合并)→ 国家 MSKU ASIN 父ASIN 店铺 运费 价格 "
        f"优惠价 评分，出「Listing」\n\n"
        "同一主键出现多次只保留第一条，取值不一致会在日志里点名；主键为空的行直接丢掉。"
        "前两组只取目录里**最新的一个文件**，Listing 则把目录里所有站点文件合到一起，"
        "旧导出不用手动清理。\n\n"
        f"**输出**:`{_OUT}`，三张 sheet 相互独立(不跨表合并)。"
    ),
    icon="table",
    order=9,
    slots=(
        SlotSpec(
            id="input_dir",
            label="运营表文件夹",
            kind="folder",
            required=True,
            patterns=PATTERNS,
            placeholder=r"D:\待整理\7\运营表",
            hint=(
                "默认工作目录下的「运营表」；放 导出产品-按SKU*.xlsx、"
                "*仓库物料库存明细*.xlsx、Listing*.xlsx"
            ),
        ),
    ),
    outputs=(
        OutputSpec(
            id="result",
            label="运营表",
            filename_pattern="运营表-{date}.xlsx",
            description=f"三张 sheet:{_SHEETS}",
        ),
    ),
    stages=(
        StageSpec("locate", "查找源文件", 10),
        StageSpec("read", "按声明取列", 65),
        StageSpec("write", "写出结果文件", 25),
    ),
    input_example={
        "slot_values": {"input_dir": r"D:\待整理\7\运营表"},
        "files": [
            {
                "name": "导出产品-按SKU-2130603787162095618.xlsx",
                "source": "领星 / 导出产品-按SKU",
                "note": "读 sheet「产品」，取 *SKU + 采购成本(CNY)",
            },
            {
                "name": "2026年12月份仓库物料库存明细-12.7.xlsx",
                "source": "仓库 / 仓库物料库存明细",
                "note": "读 sheet「库存报表」，表头在第 4 行，取 SKU + 产品重量(KG)",
            },
            {
                "name": "Listing US.xlsx / Listing JP.xlsx / ...",
                "source": "领星 / Listing",
                "note": (
                    "一站一个文件，全部合并；取 国家 MSKU ASIN 父ASIN 店铺 运费 价格 优惠价 评分"
                ),
            },
        ],
        "note": "前两组只用最新一个文件，Listing 合并全部站点文件；缺哪组就少出那张 sheet，不报错",
    },
    output_example={
        "artifacts": [
            {
                "filename": _OUT,
                "description": "产品成本 + 产品重量 + Listing",
                "sheets": [
                    {
                        "name": "产品成本",
                        "columns": ["SKU", "采购成本(CNY)"],
                        "sample_rows": [["028-AM-TA01-Brown", 62.0]],
                        "note": (
                            "来自「导出产品-按SKU」sheet「产品」；*SKU 列名带星号，产物统一成 SKU"
                        ),
                    },
                    {
                        "name": "产品重量",
                        "columns": ["SKU", "产品重量(KG)"],
                        "sample_rows": [["FC115-10in-Black", 0.375]],
                        "note": (
                            "来自「仓库物料库存明细」sheet「库存报表」；"
                            "同一 SKU 多行(不同储位)只留第一条"
                        ),
                    },
                    {
                        "name": "Listing",
                        "columns": [
                            "国家",
                            "MSKU",
                            "ASIN",
                            "父ASIN",
                            "店铺",
                            "运费",
                            "价格",
                            "优惠价",
                            "评分",
                        ],
                        "sample_rows": [
                            [
                                "美国",
                                "Procase-IPAD10TH-2Glass",
                                "B0BDKJFRX4",
                                "B0GKFMWZYX",
                                "T-US",
                                0,
                                6.99,
                                6.99,
                                4.7,
                            ]
                        ],
                        "note": "全站合并；主键 店铺+国家+MSKU 去重，运费/价格/优惠价/评分转数值",
                    },
                ],
            }
        ],
        "note": "三张表相互独立，行数各随源表；可直接粘到别的表里做 VLOOKUP",
    },
    run=pipeline.run,
    preflight=_preflight,
    data_sources=tuple(
        SourceSpec(
            name=source.name,
            channel=source.channel,
            patterns=source.patterns,
            mapping=_mapping(source),
            sheet=source.sheet,
            latest=not source.all_files,
            required=True,
            export_hint=_EXPORT_HINTS.get(source.name, ""),
            note=(
                f"{'sheet「' + source.sheet + '」' if source.sheet else '首张 sheet'}表头在第 "
                f"{source.header + 1} 行；取 "
                f"{'、'.join(column.src for column in source.columns)} 共 "
                f"{len(source.columns)} 列，其余列不读"
                + ("；全部站点文件合并" if source.all_files else "")
            ),
        )
        for source in SOURCES
    ),
    input_folder=INPUT_FOLDER,
    primary_slot="input_dir",
    output_dir_name=INPUT_FOLDER,
    tidy_patterns=PATTERNS,
)
