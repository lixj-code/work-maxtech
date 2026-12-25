"""来源清单: 把工具侧的 REGISTRY 转成前端"数据准备"页要用的说明。

只做展示,不参与运行。字段映射(SRC → 统一字段)全部从代码里现取,
所以页面上看到的字段名一定等于实际读取时用的列名,不会和实现脱节。

``EXPORT_HINTS`` 里的"导出路径"是给人看的操作提示,按来源名对照写成,
换菜单了就改这里一行,不用碰业务代码。
"""

from __future__ import annotations

from maxtech_backend.specs import SourceSpec

# 来源名 → 在 ERP 里怎么导出来(可随时改,只影响页面文案)
EXPORT_HINTS: dict[str, str] = {
    "Listing": "领星 → 销售 → Listing → 导出 Excel(全字段)",
    "销量统计": "领星 → 销售 → 销量统计 → 按 MSKU 统计 → 导出(分表/分列都行)",
    "产品表现": "领星 → 销售 → 产品表现 → MSKU 维度 → 导出",
    "库存状况报告": (
        "亚马逊后台导出原始报告(.txt) → 「库存状况报告」应用按站点合并成 "
        "fba_inventory <站点> <日期>.xlsx → 手动放进关系表目录"
    ),
}

SOURCE_NOTES: dict[str, str] = {
    "Listing": "领星原始 Listing,字段最全;同一天多份全读",
    "销量统计": "只用来补 品类/品牌,ASIN/MSKU 冲突时以 Listing 为准",
    "产品表现": "领星来源,带 SPU",
    "库存状况报告": (
        "亚马逊原报告合并产物(手动放入);第一列「文件名」解析店铺/站点"
        "(AME-US-NA→AME-US/US);sku=MSKU,asin=ASIN"
    ),
}

# 来源名 → 数据准备页展示用的渠道分组, 直接取 REGISTRY 的 channel(领星),
# 预检来源行与展示清单同源, 避免两处漂移。


def relation_sources() -> tuple[SourceSpec, ...]:
    """REGISTRY 来源定义 → 去重后的展示清单(同名不同 pattern 合并成一条)。"""
    from maxtech_backend.tools.relation_table.sources import REGISTRY

    order: list[str] = []
    table: dict[str, dict] = {}
    for source in REGISTRY:
        key = source.name
        entry = table.get(key)
        if entry is None:
            order.append(key)
            table[key] = {
                "channel": source.channel,
                "patterns": list(source.patterns),
                "mapping": dict(source.mapping),
                "sheet": source.sheet or "",
                "all_sheets": bool(source.all_sheets),
                "latest": bool(source.latest),
            }
            continue
        for pattern in source.patterns:
            if pattern not in entry["patterns"]:
                entry["patterns"].append(pattern)
        for field_name, column in source.mapping.items():
            # 同一来源的多个导出格式字段有出入时,取第一个非空的列名
            if not entry["mapping"].get(field_name) and column:
                entry["mapping"][field_name] = column

    specs: list[SourceSpec] = []
    for key in order:
        entry = table[key]
        specs.append(
            SourceSpec(
                name=key,
                channel=entry["channel"],
                patterns=tuple(entry["patterns"]),
                mapping=dict(entry["mapping"]),
                sheet=entry["sheet"],
                all_sheets=entry["all_sheets"],
                latest=entry["latest"],
                export_hint=EXPORT_HINTS.get(key, ""),
                note=SOURCE_NOTES.get(key, ""),
            )
        )
    return tuple(specs)
