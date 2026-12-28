"""通用定位工具: XPath 表、按文案找元素、可见性判断、HTML 落盘。

页面改版只改这里的 XPATH 表; 页面流程在 pages/, 各控件操作在 ui/ 其他模块。
"""

from __future__ import annotations

import datetime as dt
import os
import re
import time
from collections.abc import Sequence

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PWTimeoutError

from lingxing_download.config import LOG_DIR

CLICKABLE = ("button", "a", "[role='button']", "[role='tab']", "li", "label", "span")

PANEL_SEL = (
    ".el-popper:visible, .el-select-dropdown:visible, .el-cascader__dropdown:visible, "
    ".el-dropdown-menu:visible, .ant-select-dropdown:visible, .ant-cascader-menus:visible, "
    "[role='listbox']:visible"
)
DIALOG_SEL = ".el-dialog:visible, .ant-modal:visible, [role='dialog']:visible"
SURFACE_SEL = (
    ".el-dialog:visible, .el-drawer:visible, .el-message-box:visible, [role='dialog']:visible"
)

# 领星实测 XPath(2026-12-03): 能用定位器就别用文案扫描, 快且不会误命中。
# 2026-12-04: 纯属性/class 能表达的改用 CSS —— 领星页面 DOM 极大, 一条全页 XPath 扫描
# 要 1~2 秒, 而这些键每个任务要查十几次; CSS 走 querySelectorAll, 快一个量级。
# `:text-is()` 是 Playwright 的伪类, 语义等于原来的 normalize-space(.)='xxx'。
XPATH = {
    "country_input": "input[placeholder='国家'], input[placeholder='全部国家']",
    "reset": "button:text-is('重置')",
    "child_body": "label[class*='el-radio-button']:text-is('子体')",
    "parent_body": "label[class*='el-radio-button']:text-is('父体')",
    "cascader": "div.el-cascader__dropdown",
    "date_start": "input[placeholder='开始日期']",
    "date_end": "input[placeholder='结束日期']",
    "export_icon": "i.lx_table_download",
    "dialog_page_data": "label:text-is('按页面数据导出')",
    "dialog_confirm": "button:text-is('导出')",
    "dialog_cancel": "button:text-is('取消')",
}


def visible(loc: Locator) -> bool:
    try:
        return loc.is_visible()
    except Exception:
        return False


def by_xpath(page: Page, key: str, *, last: bool = False) -> Locator | None:
    """按 XPATH 表取第一个可见元素; 没有返回 None。"""
    loc = page.locator(XPATH[key])
    count = loc.count()
    if not count:
        return None
    indexes = range(count - 1, -1, -1) if last else range(count)
    for i in indexes:
        el = loc.nth(i)
        if visible(el):
            return el
    return None


def find_text(
    page: Page,
    texts: Sequence[str],
    *,
    scope: Locator | Page | None = None,
    timeout: int = 15000,
) -> Locator:
    """按文案找可见元素(先精确再包含)。仅在 XPath 不好写时用, 它比 XPath 慢。"""
    root = scope or page
    deadline = time.time() + timeout / 1000
    while True:
        for exact in (True, False):
            for text in texts:
                pattern = (
                    re.compile(rf"^\s*{re.escape(text)}\s*$")
                    if exact
                    else re.compile(re.escape(text))
                )
                for sel in CLICKABLE:
                    loc = root.locator(sel).filter(has_text=pattern)
                    for i in range(min(loc.count(), 6)):
                        el = loc.nth(i)
                        if visible(el):
                            return el
        if time.time() >= deadline:
            raise TimeoutError(f"页面上找不到文案: {' / '.join(texts)}")
        page.wait_for_timeout(200)


def click_text(
    page: Page,
    texts: Sequence[str],
    *,
    scope: Locator | Page | None = None,
    timeout: int = 15000,
) -> str:
    el = find_text(page, texts, scope=scope, timeout=timeout)
    label = (el.inner_text() or "").strip()[:30]
    safe_click(el)
    return label


def describe(loc: Locator, limit: int = 200) -> str:
    try:
        return loc.evaluate(f"e => e.outerHTML.slice(0, {limit})")
    except Exception:
        return ""


def save_html(loc: Locator, name: str) -> str:
    """把元素 HTML 存到 logs/, 页面改版时直接看源码改定位器, 不用截图。

    默认不存: 弹窗/级联面板的 outerHTML 有几百 KB, evaluate + 写盘每次要 1~2 秒,
    19 个站点累积就是半分钟, 且 logs/ 里会堆几百份。要排查改版时用环境变量开:
        LX_SAVE_HTML=1 python lingxing_download/main.py ...
    """
    if os.environ.get("LX_SAVE_HTML") != "1":
        return ""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = LOG_DIR / f"{name}_{dt.datetime.now():%Y%m%d_%H%M%S}.html"
        path.write_text(loc.evaluate("e => e.outerHTML"), encoding="utf-8")
        print(f"[HTML] 已保存 {path}")
        return str(path)
    except Exception as exc:
        print(f"[HTML] 保存失败: {exc}")
        return ""


def clickable(loc: Locator) -> Locator:
    """被标签层遮住的 input 换成可点击的外层容器。"""
    for cls in ("el-cascader", "el-select", "el-date-editor", "ant-select", "ant-cascader-picker"):
        ancestor = loc.locator(f"xpath=ancestor::div[contains(@class, '{cls}')]")
        if ancestor.count():
            return ancestor.first
    return loc


def safe_click(loc: Locator, attempts: int = 3) -> None:
    """点击; 别一次定生死。

    领星点完「重置」会立刻盖一层 loading 遮罩, 页面刚打开时也可能有全屏遮罩,
    这时常规点击等到超时, 而 force 点击在遮罩还在时同样会卡住(2026-12-04 连续
    3 个站点全挂在点国家触发器上)。所以: 短超时快失败 → 停 400ms 等遮罩消失 → 重试,
    第 2 次起用 force(遮罩会拦常规点击, 但元素本身是可点的)。

    单次成功时开销和普通点击一样, 只有异常路径才多花几秒。
    """
    for i in range(attempts):
        try:
            loc.click(timeout=3000, force=i > 0)
            return
        except PWTimeoutError:
            if i == attempts - 1:
                raise
            time.sleep(0.4)


def is_checked(el: Locator) -> bool | None:
    """勾选框/单选框状态; 判断不了返回 None。"""
    try:
        boxes = el.locator("input[type='checkbox'], input[type='radio']")
        if boxes.count():
            return boxes.first.is_checked()
    except Exception:
        pass
    try:
        aria = el.get_attribute("aria-checked")
        if aria in ("true", "false"):
            return aria == "true"
    except Exception:
        pass
    return None


def any_checked(scope: Locator | Page) -> bool:
    try:
        return scope.locator("input[type='checkbox']:checked").count() > 0
    except Exception:
        return False
