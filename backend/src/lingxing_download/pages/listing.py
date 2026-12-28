"""Listing 页导出: 子体 → 重置 → 国家级联 → 导出弹窗 → 全选 → 导出。

页面实测结构(2026-12-03):
- 子体/父体是 el-radio-button 单选组, 子体默认选中
- 国家是 el-cascader 多选, hover 展开父节点, 面板里有「全选」, 底部点「确定」
- 导出是工具栏最右侧无文字图标 i.iconfont.lx_table_download
"""

from __future__ import annotations

from playwright.sync_api import Page

from lingxing_download import timing
from lingxing_download.config import ALL, TEXT, Task
from lingxing_download.ui import (
    by_xpath,
    click_reset,
    close_export_dialog,
    dismiss_overlays,
    find_text,
    is_checked,
    open_export_dialog,
    open_page,
    pause_for_manual,
    prepare_export_dialog,
    safe_click,
    select_countries,
    table_total,
    wait_idle,
    wait_table,
    wait_total_settled,
)


class ListingExporter:
    page_key = "listing"  # 同 page_key 的任务共享一次页面加载(见 runner)

    def __init__(self, page: Page, task: Task) -> None:
        self.page = page
        self.task = task

    def open(self) -> None:
        """打开 Listing 页并等列表渲染; 同一页面上的多个任务只调一次。"""
        open_page(self.page, self.task.url)
        wait_table(self.page)
        wait_idle(self.page)

    def prepare_and_export(
        self, *, manual: bool = False, page_ready: bool = False
    ) -> tuple[bool, str]:
        """返回 (是否已提交导出, 说明)。筛选结果 0 条返回 (False, "跳过...")。

        page_ready=True 表示页面已被上个任务打开过: 只清残留浮层, 不重新加载。
        """
        page = self.page
        with timing.timed("复用页面清理" if page_ready else "打开 Listing 页"):
            if page_ready:
                dismiss_overlays(page)
            else:
                self.open()

        with timing.timed("切子体"):
            self._ensure_child_body()

        print(f"[步骤] {self.task.name} 重置筛选")
        with timing.timed("重置筛选"):
            click_reset(page)
            wait_idle(page)
            # 重置只是清掉上个站点残留的筛选, 紧接着就要选国家触发新查询, 所以不等总数落定,
            # 只随手读一个基准值, 用于后面判断「筛选真的生效了」
            base_total = table_total(page)

        print(f"[步骤] {self.task.name} 选择国家")
        with timing.timed("选国家"):
            select_countries(page, self.task.countries, task=self.task.name)
            wait_idle(page)
        # 点「确定」后领星会自动查询, 数据量大时要几秒才刷新; 全选不校验变化,
        # 其余站点给 15 秒宽限期要求总数变化, 过了宽限期就不再要求 ——
        # 否则总数恰好没变(如单站点数量等于全量)会白等到 90 秒超时
        with timing.timed("等筛选结果"):
            total = wait_total_settled(
                page,
                previous=None if self.task.countries == ALL else base_total,
                require_change_s=15,
                timeout_s=90,
                # 连续两轮一致才算稳定, 800ms 一轮足够, 比 1500ms 每个站点省约 1.5 秒
                interval_ms=800,
            )
        print(f"[步骤] {self.task.name} 筛选结果: {total} 条 (重置后 {base_total} 条)")

        if total == 0:
            return False, "跳过: 筛选结果共 0 条, 不导出"

        if manual:
            pause_for_manual(page, self.task.name)

        print(f"[步骤] {self.task.name} 打开导出")
        with timing.timed("打开导出弹窗"):
            dialog = open_export_dialog(page)
        with timing.timed("导出弹窗处理"):
            prepare_export_dialog(page, dialog, task=self.task.name, require_notice=True)
            wait_idle(page)
            if close_export_dialog(page, dialog):
                print(f"[步骤] {self.task.name} 导出弹窗已关闭, 页面留给下一个站点")
        return True, "已提交导出"

    def _ensure_child_body(self) -> None:
        """子体/父体是单选组, 已选子体就不动。"""
        el = by_xpath(self.page, "child_body")
        if el is None:
            el = find_text(self.page, TEXT["child_body"])
        if is_checked(el) is True:
            print("[步骤] 子体: 已是选中状态")
            return
        safe_click(el)  # 裸 click 被遮挡时会等满 30 秒
        wait_idle(self.page)
        print("[步骤] 子体: 已切换为子体")
