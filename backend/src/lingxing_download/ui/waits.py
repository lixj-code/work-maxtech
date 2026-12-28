"""等待类操作: 打开页面、等 loading/表格、等下拉面板、等导出弹窗。"""

from __future__ import annotations

import re
import time

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PWTimeoutError

from lingxing_download.ui.common import SURFACE_SEL, XPATH, safe_click, visible

PANEL_SEL = (
    ".el-popper:visible, .el-select-dropdown:visible, .el-cascader__dropdown:visible, "
    ".el-dropdown-menu:visible, .ant-select-dropdown:visible, .ant-cascader-menus:visible, "
    "[role='listbox']:visible"
)


def open_page(page: Page, url: str, timeout: int = 90000) -> None:
    """打开页面; domcontentloaded 超时但已经跳进领星时不算失败。"""
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
    except PWTimeoutError:
        if "lingxing.com" not in page.url:
            raise
        print(f"[提示] {url} 加载超时, 页面已在 {page.url}, 继续")
    # 登录态失效时 goto 会落到 /login: 当场报清楚。
    # 否则每个任务都白等 15 秒后才报「页面上找不到文案: 重置」, 把人带偏到按钮改版上。
    if _on_login_page(page):
        raise RuntimeError("领星登录态已失效, 页面停在登录页: 请先在弹出的 Chrome 里登录后重跑")


def _on_login_page(page: Page) -> bool:
    """廉价登录页判断(只看 URL 和密码框), 页面刚渲染完就能给出结果。"""
    try:
        if "/login" in page.url.lower():
            return True
        return page.locator("input[type='password']").first.is_visible()
    except Exception:  # noqa: BLE001 - 导航中查询会抛, 交给后面的步骤兜底
        return False


def wait_idle(page: Page, timeout: int = 60000) -> None:
    try:
        page.locator(".el-loading-mask:visible, .ant-spin-spinning:visible").first.wait_for(
            state="hidden", timeout=timeout
        )
    except PWTimeoutError:
        pass
    page.wait_for_timeout(300)


def wait_table(page: Page, timeout: int = 60000) -> None:
    try:
        page.locator(".el-table__row, .ant-table-row, table tbody tr").first.wait_for(
            state="visible", timeout=timeout
        )
    except PWTimeoutError:
        print("[提示] 等列表首行超时, 继续执行(可能是空数据或结构不同)")


def visible_panel(page: Page, timeout: int = 10000) -> Locator:
    """取最后弹出的下拉面板(选择器/级联/菜单)。"""
    deadline = time.time() + timeout / 1000
    while True:
        loc = page.locator(PANEL_SEL)
        for i in range(loc.count() - 1, -1, -1):
            el = loc.nth(i)
            if visible(el):
                return el
        if time.time() >= deadline:
            raise TimeoutError("下拉面板没有弹出")
        page.wait_for_timeout(150)


def cascader_panel(page: Page, timeout: int = 10000) -> Locator:
    """页面上可能有多个级联下拉(都渲染但隐藏), 只取可见的那个。"""
    loc = page.locator(XPATH["cascader"])
    deadline = time.time() + timeout / 1000
    while True:
        for i in range(loc.count() - 1, -1, -1):
            el = loc.nth(i)
            if visible(el):
                return el
        if time.time() >= deadline:
            raise TimeoutError(f"国家级联面板没有弹出, 命中 {loc.count()} 个(都不可见)")
        page.wait_for_timeout(150)


def wait_dialog(page: Page, timeout: int = 20000) -> Locator:
    dlg = page.locator(".el-dialog:visible, .ant-modal:visible, [role='dialog']:visible").last
    dlg.wait_for(state="visible", timeout=timeout)
    return dlg


def wait_export_surface(page: Page, timeout: int = 20000) -> Locator:
    """点导出后等弹窗/抽屉出现; 没出现就把当前可见浮层列出来报错。"""
    surface = page.locator(SURFACE_SEL).last
    try:
        surface.wait_for(state="visible", timeout=timeout)
        return surface
    except PWTimeoutError:
        raise RuntimeError(
            "点了导出但没出现弹窗/抽屉。当前可见浮层:\n" + overlay_dump(page)
        ) from None


def dismiss_overlays(page: Page) -> None:
    """关掉上个任务留下的弹窗/下拉/级联面板, 否则会挡住下一次点击。

    同页连跑多个任务时用: 上一个任务点完「导出」, 配置弹窗还开着(通知几秒后才消失),
    不关会遮住工具栏。Escape 关不掉的弹窗(带遮罩的配置弹窗)改点「取消」。

    注意: 这里的点击一律走 safe_click。曾经写成裸 cancel.click(), 匹配到一个不可点的
    弹窗时默认等 30 秒才超时, 整个任务直接失败(2026-12-04 listing_uk)。
    """
    for _ in range(2):
        surface = page.locator(SURFACE_SEL)
        if not (surface.count() or page.locator(PANEL_SEL).count()):
            return
        cancel = surface.last.locator("xpath=.//button[normalize-space(.)='取消']").first
        try:
            if cancel.count() and visible(cancel):
                safe_click(cancel)
            else:
                page.keyboard.press("Escape")
        except Exception:
            page.keyboard.press("Escape")
        page.wait_for_timeout(300)
    print("[提示] 还有浮层没关掉, 继续(可能会挡住点击)")


def overlay_dump(page: Page, limit: int = 10) -> str:
    lines: list[str] = []
    overlays = page.locator(
        ".el-popper, .el-dialog, .el-drawer, .el-message-box, [class*='modal'], [class*='dialog']"
    )
    for i in range(min(overlays.count(), 60)):
        el = overlays.nth(i)
        try:
            if not visible(el):
                continue
            text = re.sub(r"\s+", " ", (el.inner_text() or ""))[:80]
            cls = (el.get_attribute("class") or "")[:100]
        except Exception:
            continue
        lines.append(f"- class={cls} text={text!r}")
        if len(lines) >= limit:
            break
    return "\n".join(lines) or "(没有可见浮层)"
