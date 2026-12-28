"""销量统计导出: 页面选站点 → 导出弹窗配日期/展示维度/统计维度/币种 → 表头全选 → 导出。

和产品表现的区别(**站点选择在外部**):
- 导出弹窗里没有「国家」, 站点只能在页面工具栏的国家级联里选, 选完点「确定」页面重新查询;
- 弹窗里是「日期范围(按天/按月)」而不是粒度单选, 「展示维度」是分组下拉
  (分列显示只有按天; 分表显示才有 按小时/按天/按周/按月/按年);
- 弹窗没有「按页面数据导出」, 字段选择是「表头选择 → 全选」。

页面地址: https://erp.lingxing.com/erp/mreport/salesStat
实测(2026-12-07): 页面级联是 input[placeholder='国家']; 重置换行后要重新选国家。
"""

from __future__ import annotations

from datetime import date

from playwright.sync_api import Locator, Page

from lingxing_download import timing
from lingxing_download.config import Task
from lingxing_download.ui import (
    click_reset,
    click_tab,
    confirm_export,
    dismiss_overlays,
    open_export_dialog,
    open_page,
    pause_for_manual,
    safe_click,
    select_all_headers,
    select_countries,
    set_date_range,
    set_sales_stat_currency,
    set_sales_stat_date_granularity,
    set_sales_stat_dimension,
    set_sales_stat_display,
    wait_idle,
    wait_table,
)

# 页面顶部指标单选: 文案 → radio value(只影响页面显示, 导出口径在弹窗里选)
METRIC_VALUE = {"销量": "volume", "订单量": "order_items", "销售额": "amount"}


class SalesStatExporter:
    page_key = "sales_stat"  # 同 page_key 的任务共享一次页面加载(见 runner)

    def __init__(self, page: Page, task: Task, *, start: date, end: date) -> None:
        self.page = page
        self.task = task
        self.start = start
        self.end = end

    def open(self) -> None:
        """打开销量统计页并等表格渲染; 同一页面上的多个任务只调一次。"""
        open_page(self.page, self.task.url)
        wait_table(self.page)
        wait_idle(self.page)

    def prepare_and_export(
        self, *, manual: bool = False, page_ready: bool = False
    ) -> tuple[bool, str]:
        """返回 (是否已提交导出, 说明)。销量统计不做 0 条跳过(弹窗里拿不到条数)。"""
        page = self.page
        with timing.timed("复用页面清理" if page_ready else "打开销量统计页"):
            if page_ready:
                dismiss_overlays(page)
            else:
                self.open()

        print(f"[步骤] {self.task.name} 重置页面筛选")
        with timing.timed("重置页面筛选"):
            click_reset(page)
            wait_idle(page)

        if self.task.dim:
            with timing.timed("切统计维度 tab"):
                if click_tab(page, self.task.dim):
                    print(f"[步骤] {self.task.name} 页面 tab: {self.task.dim}")
                    wait_idle(page)

        if self.task.metric:
            with timing.timed("切指标"):
                self._set_metric(self.task.metric)

        # 站点选择在页面上(弹窗里没有国家): 选完领星会自动查询
        print(f"[步骤] {self.task.name} 页面选站点 {'/'.join(self.task.countries)}")
        with timing.timed("选站点"):
            select_countries(page, self.task.countries, task=self.task.name)
            wait_idle(page)
            page.wait_for_timeout(1500)  # 等列表按新站点重新查询

        if manual:
            pause_for_manual(page, self.task.name)

        print(f"[步骤] {self.task.name} 打开导出弹窗")
        with timing.timed("打开导出弹窗"):
            dialog = open_export_dialog(page)

        with timing.timed("配置弹窗"):
            self._configure(dialog)

        with timing.timed("表头全选"):
            select_all_headers(page, dialog)

        with timing.timed("提交导出"):
            confirm_export(page, dialog, require_notice=True)
            wait_idle(page)
        return True, "已提交导出"

    def _set_metric(self, name: str) -> None:
        value = METRIC_VALUE.get(name)
        if value is None:
            raise RuntimeError(f"未知销量统计指标 {name!r}, 可选: {' / '.join(METRIC_VALUE)}")
        radio = self.page.locator(
            f"input.el-radio-button__orig-radio[value='{value}']"
        ).first
        if not radio.count():
            print(f"[步骤] 页面没找到指标单选 {name}, 跳过(导出仍按弹窗配置)")
            return
        if radio.is_checked():
            print(f"[步骤] 指标已是 {name}")
            return
        safe_click(radio.locator("xpath=ancestor::label"))
        self.page.wait_for_timeout(300)
        wait_idle(self.page)
        print(f"[步骤] 指标: {name}")

    def _configure(self, dialog: Locator) -> None:
        page = self.page
        task = self.task
        # 先定日期粒度再填日期: 按天/按月对应两套日期控件, 顺序反了会填到隐藏控件上
        if task.granularity:
            set_sales_stat_date_granularity(page, dialog, task.granularity)
        if task.display:
            set_sales_stat_display(
                page, dialog, task.display, task.granularity or "按天"
            )
        if task.dim:
            set_sales_stat_dimension(page, dialog, task.dim)
        if task.currency:
            set_sales_stat_currency(page, dialog, task.currency)
        if task.use_date_range and self.start and self.end:
            values = set_date_range(
                page, self.start.isoformat(), self.end.isoformat(), scope=dialog
            )
            print(f"[销量统计] 日期: {values} (期望 {self.start} ~ {self.end})")
            if values != [self.start.isoformat(), self.end.isoformat()]:
                raise RuntimeError(f"日期没填进去: 读到 {values}, 期望 {self.start} ~ {self.end}")
        page.wait_for_timeout(400)
