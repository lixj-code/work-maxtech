"""导出弹窗内的筛选配置(产品表现「先点导出再在弹窗里配」)。

实测弹窗配置行(2026-12-07 复核, DOM 顺序固定):
    1. .el-select:not(.is-multiple)  第 1 个   维度
       ASIN / ASIN全球汇总 / 父ASIN / 父ASIN全球汇总 / MSKU / SKU / SPU
    2. .el-cascader                            国家   input[placeholder=全部国家]
    3. .el-select.is-multiple        第 1 个   店铺   全部店铺
    4. .el-select:not(.is-multiple)  第 2 个   币种   原币种/CNY/USD...
    5. .el-select.is-multiple        第 2 个   广告   全部广告
    6. .el-date-editor.export-date             日期   开始/结束 el-range-input
    7. .el-radio-group.export-view-type        粒度   summary/day/week/month

注意: 弹窗里还有一个「模板名称」下拉, 它是第 3 个非多选 el-select, 不要动。

踩过的坑(2026-12-07「维度/币种 下拉打不开或没有选项」, 4 个任务全挂):
- 领星把下拉面板直接挂在 **.el-select 内部**, 不是 body 末尾。全页找「最后一个可见
  .el-select-dropdown」会命中表格/筛选条上的别的面板, 所以要先按触发器作用域找。
- 弹窗刚出现 / 选完国家之后页面会重新渲染并盖一层 loading 遮罩; 遮罩在时点击会被吞掉,
  又不报错, 表现就是一直「打不开」。
- 浏览器窗口在后台或被最小化时, Chrome 把定时器节流到 1s 以上, 面板要等好几秒才弹;
  原来「点一下 + 固定等 500ms」不够, 而且下一轮重试再点一下会把已经开的面板 toggle 关掉。
所以策略改成: 先 bring_to_front + 等遮罩消失 → 面板已开着就直接用(不再点) →
否则点一次并**轮询**等面板 → 还不行用键盘 ArrowDown 兜底 → 选完回读显示值校验。
"""

from __future__ import annotations

import datetime as dt
import re
import time
from collections.abc import Sequence
from datetime import date

from playwright.sync_api import Locator, Page

from lingxing_download.config import ALL, LOG_DIR
from lingxing_download.ui.common import describe, safe_click, visible
from lingxing_download.ui.country import select_countries
from lingxing_download.ui.date import set_date_range
from lingxing_download.ui.waits import wait_idle

GRANULARITY_VALUE = {"总": "summary", "日": "day", "周": "week", "月": "month"}

PANEL_TIMEOUT_MS = 3000  # 点开后面板最多等这么久(窗口在后台被节流时要几秒)
KEYBOARD_TIMEOUT_MS = 1500  # 键盘兜底再等这么久
OPTION_TIMEOUT_MS = 1500  # 面板出来了但选项还没渲染完
RETRIES = 4


def _option_texts(panel: Locator, limit: int = 40) -> list[str]:
    out: list[str] = []
    items = panel.locator("li")
    for i in range(min(items.count(), limit)):
        el = items.nth(i)
        try:
            text = re.sub(r"\s+", " ", (el.inner_text() or "").strip())
        except Exception:
            continue
        if text and visible(el):
            out.append(text)
    return out


def _visible_select_panel(page: Page, trigger: Locator | None = None) -> Locator | None:
    """取可见的 el-select 面板。

    领星的面板挂在 .el-select 内部, 所以给了触发器就只看它自己的面板 —— 全页找
    「最后一个可见面板」会抓到表格/筛选条上残留的下拉, 然后报「选项里没有 MSKU」。
    只有触发器里一个面板都没有(万一将来改成 teleport 到 body)才退回全页兜底。
    """
    if trigger is not None:
        local = trigger.locator(".el-select-dropdown")
        if local.count():
            for i in range(local.count() - 1, -1, -1):
                el = local.nth(i)
                if visible(el):
                    return el
            return None
    loc = page.locator(".el-select-dropdown")
    for i in range(loc.count() - 1, -1, -1):
        el = loc.nth(i)
        try:
            if el.is_visible():
                return el
        except Exception:
            continue
    return None


def _wait_panel(page: Page, trigger: Locator, timeout_ms: int = PANEL_TIMEOUT_MS) -> Locator | None:
    """轮询等面板弹出; 弹出即返回(选项可能还没渲染), 超时返回 None。"""
    deadline = time.time() + timeout_ms / 1000
    while True:
        panel = _visible_select_panel(page, trigger)
        if panel is not None:
            return panel
        if time.time() >= deadline:
            return None
        page.wait_for_timeout(120)


def _wait_options(page: Page, trigger: Locator, panel: Locator) -> list[str]:
    deadline = time.time() + OPTION_TIMEOUT_MS / 1000
    while True:
        texts = _option_texts(panel)
        if texts or time.time() >= deadline:
            return texts
        panel = _visible_select_panel(page, trigger) or panel
        page.wait_for_timeout(120)


def _open_panel(page: Page, trigger: Locator) -> Locator | None:
    """打开下拉面板; 已经开着就直接返回(这时再点一下反而会关掉)。"""
    panel = _visible_select_panel(page, trigger)
    if panel is not None and _option_texts(panel):
        return panel

    safe_click(trigger)
    panel = _wait_panel(page, trigger)
    if panel is not None:
        return panel

    # 点击被遮罩吞掉时, 聚焦输入框按方向键也能把面板拉出来
    inp = trigger.locator("input").first
    try:
        if inp.count():
            inp.focus()
            page.keyboard.press("ArrowDown")
    except Exception:
        pass
    return _wait_panel(page, trigger, KEYBOARD_TIMEOUT_MS)


def _wait_dialog_ready(page: Page, dialog: Locator, timeout_ms: int = 8000) -> None:
    """等弹窗动画结束、配置行渲染出来, 再开始点下拉。

    弹窗刚出现的那几百毫秒里, 点下拉会被入场动画/遮罩吞掉(点击不报错, 只是没反应),
    这是「维度/币种 打不开」最常见的起点。
    """
    deadline = time.time() + timeout_ms / 1000
    while True:
        ready = True
        try:
            ready = dialog.evaluate(
                "e => { const s = getComputedStyle(e);"
                " return (s.opacity === '1' || s.opacity === '')"
                " && e.getClientRects().length > 0; }"
            )
        except Exception:
            pass
        if ready and dialog.locator(".el-select:not(.is-multiple)").count() >= 2:
            break
        if time.time() >= deadline:
            break
        page.wait_for_timeout(150)
    page.wait_for_timeout(250)  # 动画尾巴


def _shown_value(trigger: Locator) -> str:
    try:
        return re.sub(r"\s+", " ", (trigger.inner_text() or "")).strip()
    except Exception:
        return ""


def _dump_failure(page: Page, trigger: Locator, label: str) -> None:
    """失败现场落盘: 截图 + 触发器 HTML + 各下拉面板状态, 下次再挂能直接看。"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        shot = LOG_DIR / f"export_config_fail_{label}_{stamp}.png"
        page.screenshot(path=str(shot))
        lines = [f"label={label}", f"shown={_shown_value(trigger)!r}", describe(trigger, 500)]
        panels = page.locator(".el-select-dropdown")
        for i in range(min(panels.count(), 30)):
            el = panels.nth(i)
            lines.append(f"- dropdown[{i}] visible={visible(el)} items={_option_texts(el, 8)}")
        txt = LOG_DIR / f"export_config_fail_{label}_{stamp}.txt"
        txt.write_text("\n".join(lines), encoding="utf-8")
        print(f"[导出配置] 失败现场已存: {shot.name} / {txt.name}")
    except Exception as exc:  # 诊断代码本身不能把主流程带崩
        print(f"[导出配置] 存失败现场失败: {type(exc).__name__}: {exc}")


def _pick_option(
    page: Page, trigger: Locator, name: str, label: str, retries: int = RETRIES
) -> None:
    """点开一个 el-select 并按文案选选项, 选完回读显示值确认。"""
    options: list[str] = []
    for attempt in range(1, retries + 1):
        wait_idle(page, timeout=20000)  # 弹窗刚开 / 刚选完国家时可能还盖着 loading
        panel = _open_panel(page, trigger)
        if panel is None:
            print(f"[导出配置] {label} 第 {attempt} 次没弹出面板, 重试")
            continue

        options = _wait_options(page, trigger, panel)
        if not options:
            print(f"[导出配置] {label} 第 {attempt} 次面板是空的, 关掉重开")
            safe_click(trigger)  # 关掉空面板, 下一轮重新点开
            page.wait_for_timeout(200)
            continue

        pattern = re.compile(rf"^\s*{re.escape(name)}\s*$")
        items = panel.locator("li").filter(has_text=pattern)
        hit = None
        for i in range(min(items.count(), 30)):
            el = items.nth(i)
            if visible(el):
                hit = el
                break
        if hit is None:
            raise RuntimeError(f"「{label}」里没有 {name!r}, 可选: {options}")

        safe_click(hit)
        page.wait_for_timeout(350)
        shown = _shown_value(trigger)
        if not shown or name in shown:
            print(f"[导出配置] {label}: {name}")
            return
        print(f"[导出配置] {label} 选完显示 {shown!r}(期望 {name}), 第 {attempt} 次重试")

    _dump_failure(page, trigger, label)
    raise RuntimeError(
        f"「{label}」下拉打不开或没有选项(重试 {retries} 次), "
        f"最后一次可选: {options}, 当前显示: {_shown_value(trigger)!r}"
    )


def _plain_selects(dialog: Locator) -> Locator:
    return dialog.locator(".el-select:not(.is-multiple)")


def set_dimension(page: Page, dialog: Locator, name: str) -> None:
    """维度: ASIN / MSKU / SKU / SPU / 父ASIN / xx全球汇总。"""
    _pick_option(page, _plain_selects(dialog).nth(0), name, "维度")


def set_currency(page: Page, dialog: Locator, name: str) -> None:
    """币种: 原币种 / CNY / USD ..."""
    _pick_option(page, _plain_selects(dialog).nth(1), name, "币种")


def set_granularity(page: Page, dialog: Locator, name: str) -> None:
    """粒度: 总/日/周/月 -> radio value summary/day/week/month。"""
    value = GRANULARITY_VALUE.get(name)
    if value is None:
        raise RuntimeError(f"未知粒度 {name!r}, 可选: {' / '.join(GRANULARITY_VALUE)}")
    radio = dialog.locator(f"input.el-radio-button__orig-radio[value='{value}']").first
    if not radio.count():
        raise RuntimeError(f"导出弹窗里没找到粒度按钮 {name}({value})")
    if radio.is_checked():
        print(f"[导出配置] 粒度: {name}(本来已选中)")
        return
    safe_click(radio.locator("xpath=ancestor::label"))
    page.wait_for_timeout(300)
    print(f"[导出配置] 粒度: {name}")


def configure_export(
    page: Page,
    dialog: Locator,
    *,
    dim: str | None = None,
    countries: Sequence[str] | str = ALL,
    currency: str | None = None,
    granularity: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> None:
    """在导出弹窗里一次配完: 维度 → 国家 → 币种 → 粒度 → 日期。"""
    # 窗口在后台/最小化时 Chrome 会节流定时器, 下拉要等好几秒才弹, 先抢到前台
    try:
        page.bring_to_front()
    except Exception:
        pass
    wait_idle(page, timeout=20000)
    _wait_dialog_ready(page, dialog)

    if dim:
        set_dimension(page, dialog, dim)
    select_countries(page, countries, task="export_dialog", scope=dialog)
    if currency:
        set_currency(page, dialog, currency)
    if granularity:
        set_granularity(page, dialog, granularity)
    if start and end:
        values = set_date_range(page, start.isoformat(), end.isoformat(), scope=dialog)
        print(f"[导出配置] 日期: {values} (期望 {start} ~ {end})")
    page.wait_for_timeout(400)
