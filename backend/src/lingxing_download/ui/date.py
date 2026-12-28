"""日期范围: input[placeholder=开始日期/结束日期](readonly, 只能改原生 value + input 事件)。"""

from __future__ import annotations

from playwright.sync_api import Locator, Page

from lingxing_download.ui.common import by_xpath, visible

_SET_VALUE_JS = """(e, v) => {
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(e, v);
    e.dispatchEvent(new Event('input', { bubbles: true }));
    e.dispatchEvent(new Event('change', { bubbles: true }));
}"""


def date_inputs(page: Page, scope: Locator | None = None) -> tuple[Locator, Locator]:
    if scope is None:
        start = by_xpath(page, "date_start")
        end = by_xpath(page, "date_end")
        if start is not None and end is not None:
            return start, end

    root = scope or page
    starts = root.locator("input[placeholder*='开始日期']")
    ends = root.locator("input[placeholder*='结束日期']")
    for i in range(min(starts.count(), ends.count())):
        if visible(starts.nth(i)) and visible(ends.nth(i)):
            return starts.nth(i), ends.nth(i)
    raise RuntimeError("没找到日期范围输入框 —— 看 logs/ 里的 HTML 或截图")


def _fill(el: Locator, value: str) -> None:
    try:
        el.fill(value, timeout=2000)
        return
    except Exception:
        pass
    el.evaluate(_SET_VALUE_JS, value)


def read_value(el: Locator) -> str:
    try:
        return el.input_value()
    except Exception:
        return ""


def set_date_range(
    page: Page, start: str, end: str, scope: Locator | None = None
) -> list[str]:
    """设置日期范围, 返回输入框最终值(便于核对)。scope 给弹窗时只作用于弹窗内。"""
    start_el, end_el = date_inputs(page, scope)
    _fill(start_el, start)
    _fill(end_el, end)
    try:
        end_el.press("Enter")
    except Exception:
        pass
    page.wait_for_timeout(400)
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    return [read_value(start_el), read_value(end_el)]
