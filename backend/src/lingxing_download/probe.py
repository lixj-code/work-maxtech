"""页面探测: 分阶段把可见元素和关键 HTML 片段 dump 到一个 txt。

Listing / 产品表现会依次探测:
    1. 页面本身
    2. 国家级联面板(自动点开)
    3. 含「导出」文案的元素(含隐藏) + 「更多」菜单

找不到元素、页面改版时跑它, 按 dump 结果改 config.TEXT / COUNTRY_ALIASES 或 pages/ 定位。
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from playwright.sync_api import Locator, Page

from lingxing_download.config import (
    DOWNLOAD_CENTER_URL,
    LISTING_URL,
    PERFORMANCE_URL,
    TOOL_DIR,
)
from lingxing_download.ui import (
    button_dump,
    click_text,
    find_country_trigger,
    open_page,
    safe_click,
    visible_panel,
)

PROBE_PAGES = {
    "listing": LISTING_URL,
    "performance": PERFORMANCE_URL,
    "download_center": DOWNLOAD_CENTER_URL,
}

_EXPORT_XPATH = (
    "xpath=//i[contains(concat(' ', normalize-space(@class), ' '), ' lx_table_download ')]"
)

LOCATOR_CHECKS: dict[str, dict[str, str]] = {
    "listing": {
        "导出图标 lx_table_download": _EXPORT_XPATH,
        "子体": "xpath=//label[contains(@class,'el-radio-button')][normalize-space(.)='子体']",
        "重置": "xpath=//button[normalize-space(.)='重置']",
        "国家输入": "xpath=//input[@placeholder='国家' or @placeholder='全部国家']",
    },
    "performance": {
        "导出图标 lx_table_download": _EXPORT_XPATH,
        "重置": "xpath=//button[normalize-space(.)='重置']",
        "维度 ASIN": "xpath=//div[contains(@class,'el-tabs__item')][normalize-space(.)='ASIN']",
        "维度 MSKU": "xpath=//div[contains(@class,'el-tabs__item')][normalize-space(.)='MSKU']",
        "国家输入": "xpath=//input[@placeholder='全部国家' or @placeholder='国家']",
        "日期开始": "xpath=//input[@placeholder='开始日期']",
        "日期结束": "xpath=//input[@placeholder='结束日期']",
    },
}

_JS_INPUTS = r"""() => [...document.querySelectorAll('input')]
  .filter(e => e.offsetParent !== null)
  .slice(0, 25)
  .map(e => ({ph: e.placeholder || '', val: e.value || '', type: e.type || '',
              cls: (e.className || '').toString().slice(0, 60)}))"""


_JS_ELEMENTS = r"""(rootArg) => {
  const root = (rootArg && rootArg.nodeType === 1)
    ? rootArg
    : (rootArg ? document.querySelector(rootArg) : document);
  if (!root) return [];
  const sel = 'button, a, [role="button"], [role="tab"], [role="menuitem"], [role="option"],'
            + ' input, textarea, label, li, .el-checkbox, .el-cascader-node, .el-radio';
  const out = [];
  for (const e of root.querySelectorAll(sel)) {
    if (e.offsetParent === null) continue;
    const text = (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 40);
    const ph = e.getAttribute('placeholder') || '';
    const val = (e.value || '').toString().slice(0, 40);
    if (!text && !ph && !val) continue;
    out.push({
      tag: e.tagName.toLowerCase(),
      text: text,
      ph: ph,
      val: val,
      cls: (e.className && e.className.toString ? e.className.toString() : '').slice(0, 120),
      checked: e.checked === undefined ? '' : String(e.checked),
      aria: e.getAttribute('aria-checked') || ''
    });
    if (out.length >= 300) break;
  }
  return out;
}"""

_JS_KEYWORD = r"""(kw) => {
  const out = [];
  for (const e of document.querySelectorAll('body *')) {
    if (e.children.length > 4) continue;
    const t = (e.innerText || '').trim();
    if (!t || t.length > 12 || !t.includes(kw)) continue;
    out.push({
      tag: e.tagName.toLowerCase(),
      text: t.slice(0, 20),
      visible: e.offsetParent !== null,
      cls: (e.className && e.className.toString ? e.className.toString() : '').slice(0, 120)
    });
    if (out.length >= 40) break;
  }
  return out;
}"""


def _dump(lines: list[str], page: Page, title: str, scope: Locator | None = None) -> None:
    lines.append(f"\n## {title}")
    try:
        items = (
            scope.evaluate(_JS_ELEMENTS, None)
            if scope is not None
            else page.evaluate(_JS_ELEMENTS, None)
        )
    except Exception as exc:
        lines.append(f"(dump 失败: {type(exc).__name__}: {exc})")
        return

    for item in items:
        extra = " ".join(
            part
            for part in (
                f"ph={item['ph']}" if item["ph"] else "",
                f"value={item['val']}" if item["val"] else "",
                f"checked={item['checked']}" if item["checked"] else "",
                f"aria={item['aria']}" if item["aria"] else "",
            )
            if part
        )
        lines.append(f"<{item['tag']}> {item['text']!r} {extra}\n    class={item['cls']}")

    try:
        node = scope.first if scope is not None else page.locator("body")
        html = node.evaluate("e => e.outerHTML.slice(0, 5000)")
        lines.append("\n----- HTML(前 5000 字) -----\n" + html)
    except Exception:
        pass


def _dump_keyword(lines: list[str], page: Page, keyword: str) -> None:
    lines.append(f"\n## 含「{keyword}」的元素(可见+隐藏)")
    try:
        items = page.evaluate(_JS_KEYWORD, keyword)
    except Exception as exc:
        lines.append(f"(dump 失败: {type(exc).__name__}: {exc})")
        return
    for item in items:
        lines.append(
            f"<{item['tag']}> {item['text']!r} visible={item['visible']}\n    class={item['cls']}"
        )


def probe(page: Page, name: str) -> Path:
    url = PROBE_PAGES[name]
    lines = [f"# probe {name}", f"url: {url}", f"time: {dt.datetime.now():%Y-%m-%d %H:%M:%S}"]

    open_page(page, url)
    page.wait_for_timeout(5000)
    _dump(lines, page, "1. 页面")

    if name in ("listing", "performance"):
        try:
            safe_click(find_country_trigger(page))
            page.wait_for_timeout(1500)
            _dump(lines, page, "2. 国家级联面板", page.locator(".el-cascader__dropdown").last)
            page.keyboard.press("Escape")
            page.wait_for_timeout(400)
        except Exception as exc:
            lines.append(f"\n## 2. 国家级联面板 —— 打不开: {type(exc).__name__}: {exc}")

        lines.append("\n## 3. 可见按钮(含无文字图标按钮)")
        lines.append(button_dump(page, limit=60))
        _dump_keyword(lines, page, "导出")

        try:
            click_text(page, ("更多",), timeout=4000)
            page.wait_for_timeout(1000)
            _dump(lines, page, "4. 「更多」菜单", visible_panel(page, timeout=5000))
            page.keyboard.press("Escape")
        except Exception as exc:
            lines.append(f"\n## 4. 「更多」菜单 —— 打不开: {type(exc).__name__}: {exc}")

    text = "\n".join(lines)
    TOOL_DIR.mkdir(parents=True, exist_ok=True)
    out = TOOL_DIR / f"probe_{name}_{dt.datetime.now():%Y%m%d_%H%M%S}.txt"
    out.write_text(text, encoding="utf-8")
    print(text[:4000])
    print(f"\n...\n已完整写入 {out.resolve()}")
    return out


def check_locators(page: Page, name: str) -> None:
    """定位自检: 打印每条 XPath 命中数量与命中元素 HTML, 不点击任何东西。"""
    print(f"\n===== {name} 定位自检 =====")
    open_page(page, PROBE_PAGES[name])
    page.wait_for_timeout(4000)
    for label, xpath in LOCATOR_CHECKS[name].items():
        loc = page.locator(xpath)
        count = loc.count()
        sample = ""
        if count:
            try:
                sample = loc.first.evaluate("e => e.outerHTML.slice(0, 160)")
            except Exception:
                sample = "(读不到 outerHTML)"
        print(f"[{'OK ' if count else 'MISS'}] {label}: {count} 个 {sample}")

    print("--- 可见 input(placeholder / value) ---")
    try:
        for item in page.evaluate(_JS_INPUTS):
            print(
                f"  ph={item['ph']!r} value={item['val']!r} "
                f"type={item['type']!r} class={item['cls']}"
            )
    except Exception as exc:
        print(f"  (读取失败: {exc})")
