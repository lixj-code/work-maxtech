"""表格分页读数: 「共 N 条」+ 等筛选生效。

领星实测(2026-12-03):
- 总数在 span.el-pagination__total, 文案「共2819条」
- 选完国家点「确定」后**会自动查询**, 不用点「查询」; 但数据量大时要几秒才刷新,
  固定 sleep 不可靠, 必须轮询到总数变化并稳定
"""

from __future__ import annotations

import re
import time

from playwright.sync_api import Page

from lingxing_download.ui.common import visible

TOTAL_SEL = ".el-pagination__total, .vxe-pager--total"
LOADING_SEL = ".el-loading-mask:visible, .ant-spin-spinning:visible"
TOTAL_RE = re.compile(r"共\s*([\d,]+)\s*条")


def _loading(page: Page) -> bool:
    try:
        return page.locator(LOADING_SEL).count() > 0
    except Exception:
        return False


def table_total(page: Page) -> int | None:
    """读分页总数「共 N 条」; 读不到返回 None。"""
    loc = page.locator(TOTAL_SEL)
    for i in range(min(loc.count(), 4)):
        el = loc.nth(i)
        try:
            if not visible(el):
                continue
            match = TOTAL_RE.search(re.sub(r"\s+", " ", el.inner_text() or ""))
        except Exception:
            continue
        if match:
            return int(match.group(1).replace(",", ""))
    return None


def wait_total_settled(
    page: Page,
    *,
    previous: int | None = None,
    timeout_s: int = 90,
    require_change_s: int = 0,
    interval_ms: int = 1500,
) -> int | None:
    """等分页总数稳定后返回。

    previous 给了且 require_change_s > 0 时, 前 require_change_s 秒要求总数变得和它不同
    (说明筛选真的生效了); 过了这段宽限期就只要求稳定 —— 否则「筛选后总数恰好没变」
    (比如全站和全选结果一样)会白等到 timeout。
    previous=None 表示不校验变化, 只等稳定。
    连续两轮读数一致且没有 loading 才算稳定, 避免读到刷新中的旧值。
    """
    deadline = time.time() + timeout_s
    change_deadline = time.time() + require_change_s
    last = table_total(page)
    stable = 0
    while time.time() < deadline:
        page.wait_for_timeout(interval_ms)
        value = table_total(page)
        if value != last:
            last = value
            stable = 0
            continue
        if _loading(page):
            stable = 0
            continue
        if previous is None or value != previous or time.time() >= change_deadline:
            stable += 1
            if stable >= 2:
                return value
    return last
