"""页面导出器入口: 新增页面类型时加一个模块 + 在 build_exporter 里加一个分支。"""

from __future__ import annotations

from datetime import date
from typing import Protocol

from playwright.sync_api import Page

from lingxing_download.config import Task
from lingxing_download.pages.listing import ListingExporter
from lingxing_download.pages.performance import PerformanceExporter
from lingxing_download.pages.sales_stat import SalesStatExporter


class Exporter(Protocol):
    # 同一 page_key 的任务落在同一个页面地址上, runner 只加载一次, 后续用 page_ready 复用
    page_key: str

    def open(self) -> None: ...

    def prepare_and_export(
        self, *, manual: bool = False, page_ready: bool = False
    ) -> tuple[bool, str]: ...


def build_exporter(page: Page, task: Task, *, start: date, end: date) -> Exporter:
    """按任务所属页面造导出器; 产品表现/销量统计要带日期, Listing 不用。"""
    if task.page == "performance":
        return PerformanceExporter(page, task, start=start, end=end)
    if task.page == "sales_stat":
        return SalesStatExporter(page, task, start=start, end=end)
    return ListingExporter(page, task)
