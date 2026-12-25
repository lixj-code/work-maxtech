"""来源注册表: 顺序即各分组内的合并与去重保留顺序。新增一类源表 = 新增一个模块并在这里登记。

「分组」是业务口径,允许多个来源共用一个分组(如销量统计的分表/分列两种导出),
一个来源 = 一行匹配规则,便于按规则统计文件数与行数。
2026-12-01 起只保留领星来源(积加来源整组下线)。
"""

from maxtech_backend.tools.relation_table.sources import (
    inventory_health,
    listing,
    performance,
    sales_stat,
)

REGISTRY = (
    # 领星
    listing.SOURCE,
    sales_stat.SOURCE_TABLE,  # 销量统计-分表显示
    sales_stat.SOURCE_COLUMN,  # 销量统计-分列显示
    performance.SOURCE,
    inventory_health.SOURCE,  # 库存状况报告(fba_inventory_health_report 结果表,手动放)
)
