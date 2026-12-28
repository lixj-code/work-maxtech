"""销量统计导出弹窗的控件操作(2026-12-07 实测)。

弹窗结构(都是 class 定位, 不用序号, 因为页面 DOM 一直在变):
- 日期范围: `.el-select.search-time-field`(按天/按月) + `.el-date-editor--daterange`
  (DOM 里还有一份 display:none 的按月版, 只取可见的那个)
- 展示维度: `.el-select.group-select` 是**分组下拉**:
    组「销量/订单量/销售额分列显示」下只有「按天」
    组「销量/订单量/销售额分表显示」下有 按小时/按天/按周/按月/按年
- 统计维度: `.el-select.type`  → ASIN / 父ASIN / MSKU / SKU / SPU / 业绩归属人 / 开发人
- 币种:     `.el-select.unit`  → 原币种 / CNY / USD / EUR / GBP
- 表头选择: 「全选」是 section 标题右侧的 text button, 点一次把所有字段勾上
  (实测 16 → 18; 只勾字段, 不会勾下面的「汇总同MSKU不同店铺的数据」)
"""

from __future__ import annotations

from playwright.sync_api import Locator, Page

from lingxing_download.ui.common import safe_click, visible
from lingxing_download.ui.export_config import _pick_option, _visible_select_panel
from lingxing_download.ui.waits import wait_idle


def _dialog_select(dialog: Locator, selector: str, label: str) -> Locator:
    """取弹窗里第一个可见的指定下拉; 找不到直接报错(不静默用别的控件)。"""
    loc = dialog.locator(selector)
    for i in range(loc.count()):
        if visible(loc.nth(i)):
            return loc.nth(i)
    raise RuntimeError(f"销量统计导出弹窗里没找到「{label}」下拉({selector})")


def _group_item(page: Page, panel: Locator, group_title: str, item_text: str) -> Locator | None:
    """分组下拉里按「组标题 + 选项文案」定位 li。"""
    groups = panel.locator("ul.el-select-group__wrap")
    for i in range(groups.count()):
        group = groups.nth(i)
        try:
            title = (group.locator(".el-select-group__title").inner_text() or "").strip()
        except Exception:
            continue
        if group_title not in title:
            continue
        items = group.locator("li.el-select-dropdown__item")
        for j in range(min(items.count(), 20)):
            item = items.nth(j)
            if (item.inner_text() or "").strip().startswith(item_text) and visible(item):
                return item
    return None


def set_display(page: Page, dialog: Locator, display: str = "分列显示", granularity: str = "按天") -> None:
    """展示维度: 选「分列显示/分表显示」组里的目标粒度。已选中就不点。"""
    trigger = _dialog_select(dialog, ".el-select.group-select", "展示维度")
    current = (trigger.inner_text() or "").replace("\n", " ")
    if display in current and granularity in current:
        print(f"[销量统计] 展示维度已是 {display}/{granularity}")
        return

    options: list[str] = []
    for _ in range(3):
        safe_click(trigger)
        page.wait_for_timeout(700)
        panel = _visible_select_panel(page)
        if panel is None:
            continue
        options = [
            text.strip()
            for text in panel.locator("li").all_inner_texts()
            if text.strip()
        ]
        item = _group_item(page, panel, display, granularity)
        if item is not None:
            selected = "selected" in (item.get_attribute("class") or "")
            if not selected:
                safe_click(item)
                page.wait_for_timeout(500)
            print(f"[销量统计] 展示维度: {display} / {granularity}")
            return
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
    raise RuntimeError(f"「展示维度」里没有 {display} / {granularity}, 可选: {options}")


def set_date_granularity(page: Page, dialog: Locator, name: str) -> None:
    """日期范围下拉: 按天 / 按月。"""
    trigger = _dialog_select(dialog, ".el-select.search-time-field", "日期范围")
    current = (trigger.inner_text() or "").strip()
    if name and name in current:
        print(f"[销量统计] 日期范围已是 {name}")
        return
    _pick_option(page, trigger, name, "日期范围")


def set_dimension(page: Page, dialog: Locator, name: str) -> None:
    """统计维度: ASIN / 父ASIN / MSKU / SKU / SPU / 业绩归属人 / 开发人。"""
    trigger = _dialog_select(dialog, ".el-select.type", "统计维度")
    current = (trigger.inner_text() or "").strip()
    if name and current == name:
        print(f"[销量统计] 统计维度已是 {name}")
        return
    _pick_option(page, trigger, name, "统计维度")


def set_currency(page: Page, dialog: Locator, name: str) -> None:
    """币种: 原币种 / CNY / USD / EUR / GBP。"""
    trigger = _dialog_select(dialog, ".el-select.unit", "币种")
    current = (trigger.inner_text() or "").strip()
    if name and current == name:
        print(f"[销量统计] 币种已是 {name}")
        return
    _pick_option(page, trigger, name, "币种")


def _field_state(dialog: Locator) -> tuple[int, int]:
    """(已勾字段数, 字段总数)。「汇总同MSKU不同店铺的数据」不是字段, 先扣掉。"""
    try:
        return dialog.evaluate(
            """root => {
              const boxes = [...root.querySelectorAll('label.el-checkbox')]
                .filter(l => !(l.innerText || '').includes('汇总'));
              const inputs = boxes.map(l => l.querySelector('input.el-checkbox__original')).filter(Boolean);
              return [inputs.filter(b => b.checked).length, inputs.length];
            }"""
        )
    except Exception:
        return (-1, -1)


def select_all_headers(page: Page, dialog: Locator) -> None:
    """表头选择 → 全选。

    「全部勾满」后领星会把「全选」入口收起来(第二次复用时实测找不到按钮),
    所以按钮不在时按勾选状态判断: 字段全勾着就放过, 没勾满才提示人工确认。
    """
    button = dialog.locator("xpath=.//button[.//span[normalize-space(.)='全选']]").first
    if button.count():
        safe_click(button)
        page.wait_for_timeout(900)
        wait_idle(page)
    else:
        print("[销量统计] 弹窗里没有「全选」入口(通常表示上次已全选)")

    checked, total = _field_state(dialog)
    if checked == 0:
        raise RuntimeError("表头一个字段都没勾上, 拒绝提交")
    if total > 0 and checked < total:
        print(f"[销量统计] ⚠ 表头只勾了 {checked}/{total}, 导出列会少, 请核对")
    else:
        print(f"[销量统计] 表头已全选: {checked}/{total} 个字段")
