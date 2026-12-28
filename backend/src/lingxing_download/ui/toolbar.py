"""工具栏操作: 导出图标、重置、tab 切换、按当前值选下拉、手动暂停。

导出按钮没有文字, 只能靠图标 class: <button class="is-icon"><i class="iconfont lx_table_download"></i></button>
注意同页还有 lx_tab_download(收藏), 必须精确匹配, 否则会点错。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PWTimeoutError

from lingxing_download.ui.common import (
    XPATH,
    by_xpath,
    click_text,
    clickable,
    describe,
    safe_click,
    visible,
)
from lingxing_download.ui.waits import visible_panel, wait_export_surface


def find_export_icon(page: Page) -> Locator | None:
    loc = page.locator(XPATH["export_icon"])
    for i in range(min(loc.count(), 5)):
        el = loc.nth(i)
        if visible(el):
            return el
    alt = page.locator("i[class*='download']:not([class*='tab_download'])")
    for i in range(min(alt.count(), 5)):
        el = alt.nth(i)
        if visible(el):
            return el
    return None


def _maybe_menu_export(page: Page) -> None:
    """图标可能只是下拉触发器: 展开了含「导出」的菜单就点菜单项。"""
    if page.locator(".el-dialog:visible, .el-drawer:visible").count():
        return
    try:
        # 实测点图标是直接弹窗、没有菜单; 这里只是兜底, 别等太久
        panel = visible_panel(page, timeout=400)
    except TimeoutError:
        return
    try:
        text = panel.inner_text() or ""
    except Exception:
        return
    if "导出" not in text or panel.locator("input[type='checkbox']").count():
        return
    try:
        click_text(page, ("导出",), scope=panel, timeout=2500)
        print("[导出] 展开的菜单里点了「导出」")
    except TimeoutError:
        pass


def wait_export_ready(page: Page, timeout: int = 30000) -> None:
    """等工具栏渲染出导出图标。页面首屏异步渲染, 打开后立刻点会找不到入口。"""
    try:
        page.locator(XPATH["export_icon"]).first.wait_for(state="visible", timeout=timeout)
    except PWTimeoutError:
        print(f"[导出] 等导出图标超时 {timeout // 1000}s, 继续尝试其它入口")


def click_export(page: Page) -> str:
    """点导出: 精确图标 → 按钮文案 → 「更多」菜单。"""
    wait_export_ready(page)
    icon = find_export_icon(page)
    if icon is not None:
        print(f"[导出] 命中图标: {describe(icon)}")
        safe_click(icon)
        page.wait_for_timeout(300)
        _maybe_menu_export(page)
        return "icon"

    try:
        page.get_by_role("button", name="导出", exact=True).first.click(timeout=2500)
        print("[导出] 点到文案为「导出」的按钮")
        page.wait_for_timeout(500)
        _maybe_menu_export(page)
        return "text"
    except Exception:
        pass

    try:
        click_text(page, ("更多",), timeout=2500)
        panel = visible_panel(page, timeout=3000)
        click_text(page, ("导出",), scope=panel, timeout=3000)
        print("[导出] 从「更多」菜单进入")
        return "more-menu"
    except (TimeoutError, RuntimeError):
        page.keyboard.press("Escape")

    raise RuntimeError("没找到「导出」入口。工具栏按钮:\n" + button_dump(page))


def _visible_messages(page: Page) -> str:
    """页面上正在显示的提示条文案(领星限频/报错会走 el-message)。"""
    loc = page.locator(".el-message, .ant-message-notice, .el-notification")
    out: list[str] = []
    for i in range(min(loc.count(), 5)):
        el = loc.nth(i)
        try:
            if not visible(el):
                continue
            text = " ".join((el.inner_text() or "").split())
        except Exception:
            continue
        if text and text not in out:
            out.append(text)
    return " / ".join(out)


def open_export_dialog(
    page: Page,
    timeout_ms: int = 8000,
    reload: Callable[[], None] | None = None,
    retries: int = 4,
) -> Locator:
    """点导出并等弹窗出现; 没弹就退避重试, 有 reload 的页面每次先重新加载。

    踩过的坑(2026-12-07 销量对比-周, 4 个任务只提交了 2 个): 同一个产品表现页上
    第 1 个任务提交导出后, 导出图标还在、点了也不报错, 但弹窗 40 多秒都不出来;
    隔 50 秒换一份干净页面再点就正常。可能是页面状态坏了, 也可能是领星对提交导出限频。
    所以失败路径不再原地连点两下: 每次重试先等一会儿(5s/10s/20s 退避) + 重载页面,
    两种原因都能覆盖; 真失败时把页面上的提示条文案带进错误, 方便下一步判断。
    reload 只在「筛选全在弹窗里」的页面传(产品表现); Listing/销量统计的站点选在页面上,
    重载会把已选条件清掉, 这两个页面不传。
    """
    last_error: RuntimeError | None = None
    for attempt in range(1, retries + 1):
        if attempt > 1:
            delay_ms = 5000 * 2 ** (attempt - 2)  # 5s / 10s / 20s
            page.wait_for_timeout(delay_ms)
            if reload is not None:
                print(f"[导出] 第 {attempt} 次重试: 重新加载页面(已等 {delay_ms // 1000}s)")
                reload()
            else:
                print(f"[导出] 第 {attempt} 次重试: 已等 {delay_ms // 1000}s")
        click_export(page)
        try:
            return wait_export_surface(page, timeout=timeout_ms)
        except RuntimeError as exc:
            last_error = exc
            toast = _visible_messages(page)
            print(
                f"[导出] 第 {attempt} 次点了导出但弹窗没出现"
                + (f", 页面提示: {toast}" if toast else "")
            )
    assert last_error is not None
    raise last_error


def button_dump(page: Page, limit: int = 30) -> str:
    """可见按钮的文案/title/class/HTML 片段, 用于定位无文字图标按钮。"""
    lines: list[str] = []
    buttons = page.locator("button")
    for i in range(min(buttons.count(), 200)):
        el = buttons.nth(i)
        try:
            if not visible(el):
                continue
            text = (el.inner_text() or "").strip()[:20]
            title = el.get_attribute("title") or ""
            cls = (el.get_attribute("class") or "")[:70]
            html = el.evaluate("e => e.outerHTML.slice(0, 180)")
        except Exception:
            continue
        lines.append(f"- text={text!r} title={title!r} class={cls}\n  {html}")
        if len(lines) >= limit:
            break
    return "\n".join(lines)


def click_reset(page: Page) -> None:
    el = by_xpath(page, "reset")
    if el is not None:
        safe_click(el)  # 裸 click 被遮挡时会等满 30 秒
        return
    click_text(page, ("重置",))


def click_tab(page: Page, name: str) -> bool:
    """维度/时间粒度这类 tab: //div[contains(@class,'el-tabs__item')][text()='ASIN']。"""
    loc = page.locator(
        f"xpath=//div[contains(@class,'el-tabs__item')][normalize-space(.)='{name}']"
    )
    for i in range(min(loc.count(), 5)):
        el = loc.nth(i)
        if visible(el):
            safe_click(el)
            return True
    return False


def click_select_by_value(page: Page, current_values: Sequence[str]) -> bool:
    """按当前显示值定位下拉(如币种显示原币种), 点开它。"""
    inputs = page.locator("input.el-input__inner")
    for i in range(min(inputs.count(), 40)):
        el = inputs.nth(i)
        try:
            if not visible(el):
                continue
            value = (el.input_value() or "").strip()
        except Exception:
            continue
        if value in current_values:
            safe_click(clickable(el))
            return True
    return False


def set_choice(page: Page, option: str, *, group: str | None = None) -> bool:
    """设单选/下拉: 先 tab, 再按文案点, 最后点分组触发器后从面板选。"""
    if click_tab(page, option):
        return True
    try:
        click_text(page, (option,), timeout=2000)
        return True
    except TimeoutError:
        pass

    if group:
        try:
            click_text(page, (group,), timeout=2000)
            panel = visible_panel(page, timeout=3000)
            click_text(page, (option,), scope=panel, timeout=3000)
            page.keyboard.press("Escape")
            page.wait_for_timeout(200)
            return True
        except (TimeoutError, RuntimeError):
            page.keyboard.press("Escape")
    return False


def pause_for_manual(page: Page, name: str) -> None:
    page.bring_to_front()
    print(f"\n[手动确认] {name}: 页面设置已自动完成, 请在浏览器里核对(可手动修正)。")
    input("           确认无误后回到终端按回车继续导出...")

