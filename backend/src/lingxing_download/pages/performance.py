"""产品表现导出: **直接点导出 → 在导出弹窗里配全部筛选 → 字段全选 → 导出**。

为什么不按「先在页面上筛选再导出」:
- 弹窗里自带完整配置行(维度/国家/店铺/币种/广告/日期/粒度), 一次配完, 不用碰外层页面控件;
- 外层筛选控件会被折叠面板、滚动、默认值干扰, 弹窗里是稳定的一套。

页面地址: https://erp.lingxing.com/erp/productExpressionNew
弹窗控件定位见 ui/export_config.py 顶部注释。
"""

from __future__ import annotations

from datetime import date

from playwright.sync_api import Page

from lingxing_download import timing
from lingxing_download.config import Task
from lingxing_download.ui import (
    click_reset,
    close_export_dialog,
    configure_export,
    confirm_export,
    dismiss_overlays,
    open_export_dialog,
    open_page,
    pause_for_manual,
    prepare_export_fields,
    save_html,
    wait_idle,
)


class PerformanceExporter:
    page_key = "performance"  # 同 page_key 的任务共享一次页面加载(见 runner)

    def __init__(self, page: Page, task: Task, *, start: date, end: date) -> None:
        self.page = page
        self.task = task
        self.start = start
        self.end = end

    def open(self) -> None:
        """打开产品表现页; 同一页面上的多个任务只调一次。"""
        open_page(self.page, self.task.url)
        wait_idle(self.page)

    def prepare_and_export(
        self, *, manual: bool = False, page_ready: bool = False
    ) -> tuple[bool, str]:
        """返回 (是否已提交导出, 说明)。

        产品表现的筛选都在弹窗里, 导出前拿不到「共 N 条」, 所以不做 0 条跳过。
        page_ready=True 表示页面已被上个任务打开过: 只清残留浮层, 不重新加载。
        """
        page = self.page
        with timing.timed("复用页面清理" if page_ready else "打开产品表现页"):
            if page_ready:
                dismiss_overlays(page)
            else:
                self.open()

        # 弹窗配置行会带着页面当前的筛选(默认可能是上次留下的巴西), 先重置清空再打开
        print(f"[步骤] {self.task.name} 重置页面筛选")
        with timing.timed("重置页面筛选"):
            click_reset(page)
            wait_idle(page)

        print(f"[步骤] {self.task.name} 直接点导出, 筛选在弹窗里配")
        with timing.timed("打开导出弹窗"):
            # 产品表现的筛选全在弹窗里, 重载页面不会丢条件: 弹窗不弹就重载再来一次
            dialog = open_export_dialog(
                page, reload=lambda: (open_page(page, self.task.url), wait_idle(page))
            )
            save_html(dialog, f"dialog_{self.task.name}")

        with timing.timed("配置弹窗筛选"):
            configure_export(
                page,
                dialog,
                dim=self.task.dim,
                countries=self.task.countries,
                currency=self.task.currency,
                granularity=self.task.granularity,
                start=self.start if self.task.use_date_range else None,
                end=self.end if self.task.use_date_range else None,
            )

        if manual:
            pause_for_manual(page, self.task.name)

        with timing.timed("字段全选"):
            prepare_export_fields(page, dialog, task=self.task.name)
        with timing.timed("提交导出"):
            confirm_export(page, dialog, require_notice=True)
            wait_idle(page)
            close_export_dialog(page, dialog)
        return True, "已提交导出"
