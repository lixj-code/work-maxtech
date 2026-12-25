"""库存表汇总: 把各站点库存表的「库存监测」sheet 汇总成一份分站点 xlsx。

与其它工具一样, 业务代码只做「读文件 → 汇总 → 写文件」,
网页层的进度/日志/产物通过 ``pipeline.run(ctx)`` 里的 RunContext 汇报。
"""

from maxtech_backend.tools.inventory_summary.constants import INPUT_FOLDER, PATTERN, SHEET_NAME

__all__ = ["INPUT_FOLDER", "PATTERN", "SHEET_NAME"]
