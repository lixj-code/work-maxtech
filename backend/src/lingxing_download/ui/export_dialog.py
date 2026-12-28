"""导出弹窗: 勾「数据筛选-按页面数据导出」→ 字段全选 → 点「导出」。

实测(2026-12-03):
- 数据筛选默认已勾「按页面数据导出」
- 「导出字段」右侧按钮显示「取消全选」= 当前已全选, 此时点了反而取消全部
- 右下角确认按钮文案是「导出」, 不是「确定」
"""

from __future__ import annotations

import datetime as dt
import time

from playwright.sync_api import Locator, Page

from lingxing_download.config import LOG_DIR
from lingxing_download.ui.common import is_checked, safe_click, save_html, visible

PAGE_DATA_LABEL = ".//label[normalize-space(.)='按页面数据导出']"
CONFIRM_BTN = ".//button[normalize-space(.)='导出']"

# 提交通知: 「导出文件准备中」/「导出文件准备完毕」都算; 页面上的刊登队列/调价队列
# 提示是别的操作留下的噪音, 不能当成导出提交成功。
SUBMIT_OK_WORDS = ("导出文件准备", "导出中心")
SUBMIT_NOISE_WORDS = ("调价队列", "刊登队列", "自动配对")
# 领星明确拒绝这次导出时弹的红字; 详见 ExportRejected
REJECT_WORDS = ("最多", "分批导出", "导出失败", "操作频繁", "请勿重复", "不能为空")


class ExportRejected(RuntimeError):
    """领星拒绝了这次导出(任务没建成), message 是领星给的原话。

    例: 「单次导出最多100万行，请增加筛选，分批导出」—— 同样的筛选再提交一次还是被拒,
    所以调用方不要重试, 直接把原因报给用户。
    """


def _first_visible(loc: Locator) -> Locator | None:
    for i in range(min(loc.count(), 6)):
        el = loc.nth(i)
        if visible(el):
            return el
    return None


# Listing 弹窗文案是「全选/取消全选」, 产品表现弹窗是「全选所有/取消全选」, 都要认
_FIELD_TOGGLE_XPATH = (
    ".//{tag}[normalize-space(.)='全选' or normalize-space(.)='全选所有'"
    " or normalize-space(.)='取消全选' or normalize-space(.)='取消全选所有']"
)


def _field_toggle(dialog: Locator) -> Locator | None:
    """「全选 / 全选所有」切换按钮。"""
    for tag in ("button", "span", "a"):
        el = _first_visible(dialog.locator(f"xpath={_FIELD_TOGGLE_XPATH.format(tag=tag)}"))
        if el is not None:
            return el
    return None


def prepare_export_dialog(
    page: Page, dialog: Locator, *, task: str = "dialog", require_notice: bool = True
) -> None:
    """弹窗三步处理; 结束后导出任务已提交。

    所有导出页面(Listing / 产品表现)点导出后都会弹「导出文件准备中」,
    所以默认要求等不到通知就报错, 避免任务没生成却继续干等导出中心。
    """
    prepare_export_fields(page, dialog, task=task)
    confirm_export(page, dialog, require_notice=require_notice)


def _checked_fields(dialog: Locator) -> int:
    """弹窗里已勾选的字段数; 读不到返回 -1。"""
    try:
        return dialog.evaluate(
            "root => [...root.querySelectorAll('input.el-checkbox__original')]"
            ".filter(b => b.checked).length"
        )
    except Exception:
        return -1


def _total_fields(dialog: Locator) -> int:
    """弹窗里一共有多少个字段勾选框; 读不到返回 0。"""
    try:
        return dialog.evaluate(
            "root => root.querySelectorAll('input.el-checkbox__original').length"
        )
    except Exception:
        return 0


def _wait_field_count(page: Page, dialog: Locator, timeout_s: float = 4.0) -> int:
    """等勾选数量稳定: 点完「全选」数字还会往上跳几秒, 读早了会以为只选中 1 个。"""
    deadline = time.time() + timeout_s
    last = -1
    stable = 0
    while time.time() < deadline:
        count = _checked_fields(dialog)
        if count > 0 and count == last:
            stable += 1
            if stable >= 2:
                return count
        else:
            last = count
            stable = 0
        page.wait_for_timeout(250)
    return _checked_fields(dialog)


def _wait_total_fields(page: Page, dialog: Locator, timeout_s: float = 6.0) -> int:
    """等字段树把勾选框渲染出来(数量连续两次相同), 再点「全选」才不会只勾到 1 个。

    2026-12-11 listing_ae / listing_uk 都是「点了全选, 当前选中 1 个字段」:
    树还没渲染完就点, 只勾到第一个。等总数稳定再点, 一次就到位。
    """
    deadline = time.time() + timeout_s
    last = -1
    stable = 0
    while time.time() < deadline:
        total = _total_fields(dialog)
        if total > 0 and total == last:
            stable += 1
            if stable >= 2:
                return total
        else:
            last = total
            stable = 0
        page.wait_for_timeout(200)
    return _total_fields(dialog)


def prepare_export_fields(page: Page, dialog: Locator, *, task: str = "dialog") -> None:
    """只做「按页面数据导出」+ 字段全选, 不点导出。

    产品表现需要在点导出之前先在弹窗里配筛选(维度/国家/币种/日期/粒度), 所以拆开。
    """
    save_html(dialog, f"dialog_{task}")

    label = _first_visible(dialog.locator(f"xpath={PAGE_DATA_LABEL}"))
    if label is None:
        print("[导出弹窗] 没找到「按页面数据导出」, 跳过")
    elif is_checked(label) is True:
        print("[导出弹窗] 「按页面数据导出」已勾选")
    else:
        safe_click(label)
        page.wait_for_timeout(250)
        print("[导出弹窗] 已勾选「按页面数据导出」")

    total = _wait_total_fields(page, dialog)  # 字段树渲染完再点「全选」
    toggle = _field_toggle(dialog)
    clicked = False
    if toggle is None:
        print("[导出弹窗] 没找到「全选/取消全选」按钮, 跳过")
    elif "取消全选" in (toggle.inner_text() or ""):
        print("[导出弹窗] 字段已是全选(按钮显示「取消全选」), 不点")
    else:
        label_text = (toggle.inner_text() or "").strip()
        safe_click(toggle)
        clicked = True
        count = _wait_field_count(page, dialog)
        print(f"[导出弹窗] 已点「{label_text}」, 当前选中 {count} 个字段")

    count = _checked_fields(dialog)
    total = _total_fields(dialog)
    if count == 0:
        raise RuntimeError("导出字段一个都没选中, 拒绝提交(检查「全选所有」按钮)")

    # 字段树是懒渲染: 列表还没加载完就点「全选」只会勾到 1 个字段, 领星那边要么建出
    # 只有一列的任务, 要么干脆不落库(2026-12-11 listing_ae 丢的就是 1 个字段;
    # listing_uk 第一次也是 1/56)。等一拍重点, 最多 3 次, 仍不对就不允许提交。
    for attempt in range(2, 4):
        if not (clicked and total > 1 and count < min(5, total)):
            break
        page.wait_for_timeout(1200 * attempt)
        safe_click(toggle)
        count = _wait_field_count(page, dialog)
        total = _total_fields(dialog)
        print(f"[导出弹窗] 字段只勾到 {count}/{total} 个, 第 {attempt} 次重点「全选」")
    if clicked and total > 1 and count < min(5, total):
        raise RuntimeError(
            f"导出字段只选中 {count}/{total} 个, 疑似字段列表没加载完, 拒绝提交"
        )


def _visible_notices(page: Page) -> set[str]:
    """当前「看得见」的通知文案。

    领星的通知关掉后节点会在 DOM 里留一会儿(display:none), 只读 inner_text 不看可见性,
    点完导出立刻就能命中上一条残留, 于是把「没提交成功」当成成功 —— 2026-12-11 运营表
    listing_ae 就是这样丢的: 那条导出压根没进导出中心, 认领只到 4/5。
    """
    texts: set[str] = set()
    for sel in (".el-notification__title", ".el-message__content"):
        loc = page.locator(sel)
        for i in range(min(loc.count(), 5)):
            el = loc.nth(i)
            if not visible(el):
                continue
            try:
                texts.add((el.inner_text() or "").strip())
            except Exception:
                continue
    return texts


_SEEN_ATTR = "data-ds-seen"

# 点之前给「已经挂在页面上」的通知打个标记, 之后只认没有标记的新节点。
# 不能按文案忽略: 上一单的「导出文件准备完毕」和新的一单文案一模一样,
# 按文案忽略会把新通知一起吞掉(2026-12-11 英国站就这样冤枉等了 40 秒,
# 明明提交成功, 又重建一遍, 导出中心多出一行重复任务)。
_MARK_JS = """
(attr) => {
  let n = 0;
  document.querySelectorAll('.el-notification, .el-message').forEach((el) => {
    const st = window.getComputedStyle(el);
    const box = el.getBoundingClientRect();
    if (st.display === 'none' || st.visibility === 'hidden' || box.width === 0) return;
    el.setAttribute(attr, '1');
    n += 1;
  });
  return n;
}
"""

_POLL_JS = r"""
(attr) => {
  const out = [];
  const sel = '.el-notification:not([' + attr + ']), .el-message:not([' + attr + '])';
  for (const el of document.querySelectorAll(sel)) {
    const st = window.getComputedStyle(el);
    const box = el.getBoundingClientRect();
    if (st.display === 'none' || st.visibility === 'hidden' || box.width === 0) continue;
    const t = (el.innerText || '').trim().replace(/\s+/g, ' ');
    if (t) out.push(t);
  }
  return out;
}
"""

_CLEAR_JS = """
(attr) => {
  document.querySelectorAll('[' + attr + ']').forEach((el) => el.removeAttribute(attr));
  return true;
}
"""


def mark_visible_notices(page: Page) -> int:
    """给当前可见通知打标记; 返回标记了几个。"""
    try:
        return int(page.evaluate(_MARK_JS, _SEEN_ATTR) or 0)
    except Exception:
        return 0


def clear_notice_marks(page: Page) -> None:
    """清掉标记, 免得同一节点被复用时把下一次提交当成旧通知。"""
    try:
        page.evaluate(_CLEAR_JS, _SEEN_ATTR)
    except Exception:
        pass


def wait_submit_notice(
    page: Page, timeout_s: int = 40, ignore: set[str] | None = None
) -> bool:
    """点导出后等提交通知 —— 这才是任务真的进导出中心的信号。

    实测: 点「导出」后约 2.5 秒弹出 h2.el-notification__title「导出文件准备中」,
    此时配置弹窗还开着(可见), 所以不能靠「弹窗消失」判断提交成功;
    通知几秒后自己会消失, 必须边点边轮询等它出现。

    文案不止一种: 同一筛选重复导出时领星会直接给「导出文件准备完毕」(2026-12-04
    listing_tr 就是这样), 所以只认前缀「导出文件准备」。页面上还常堆着「提交成功,
    请前往刊登队列」这类无关通知, 用 SUBMIT_NOISE_WORDS 排掉。
    """
    deadline = time.time() + timeout_s
    seen_texts: list[str] = []  # 等待期间出现过的所有新通知, 超时后原样打出来定位
    try:
        while time.time() < deadline:
            try:
                items = page.evaluate(_POLL_JS, _SEEN_ATTR) or []
            except Exception:
                items = []
            for text in items:
                if text not in seen_texts:
                    seen_texts.append(text)
                    print(f"[导出弹窗] 新通知: {text}")
                if any(word in text for word in REJECT_WORDS) and not any(
                    ok in text for ok in SUBMIT_OK_WORDS
                ):
                    raise ExportRejected(text)
                if any(word in text for word in SUBMIT_OK_WORDS) and not any(
                    noise in text for noise in SUBMIT_NOISE_WORDS
                ):
                    return True
            page.wait_for_timeout(250)
        if seen_texts:
            print(f"[导出弹窗] {timeout_s}s 内没等到提交通知; 期间出现过的通知: {seen_texts}")
        else:
            print(f"[导出弹窗] {timeout_s}s 内页面上没有任何新通知")
        return False
    finally:
        clear_notice_marks(page)


def close_export_dialog(page: Page, dialog: Locator | None = None) -> bool:
    """提交后关掉导出弹窗, 把页面干净地留给下一个任务。

    不关的话遮罩一直在: 下一个任务点导出图标「点得动但不弹窗」, 只能整页重载 ——
    Listing 每重载一次就白花 8 秒(2026-12-11 一批 5 个站点, 光重载就 45 秒)。
    点右上角 X, 点不到再点「取消」, 都不行按 Esc。
    """
    target = (
        dialog
        if dialog is not None and dialog.count()
        else page.locator(".el-dialog:visible, .ant-modal:visible, [role='dialog']:visible").last
    )
    try:
        if not visible(target):
            return True
    except Exception:
        return True
    for sel in (
        "xpath=.//button[contains(@class,'el-dialog__headerbtn')]",
        "xpath=.//button[normalize-space(.)='取消']",
    ):
        btn = target.locator(sel).first
        try:
            if btn.count() and visible(btn):
                safe_click(btn)
                page.wait_for_timeout(250)
                if not visible(target):
                    return True
        except Exception:
            continue
    try:
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)
        return not visible(target)
    except Exception:
        return False


def _save_failure_shot(page: Page) -> str:
    """提交失败时存一张截图 + 页面可见提示, 便于事后定位(偶发超时时尤其有用)。"""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        path = LOG_DIR / f"submit_fail_{dt.datetime.now():%Y%m%d_%H%M%S}.png"
        page.screenshot(path=str(path), full_page=False)
    except Exception:
        return ""
    hints: list[str] = []
    for sel in (".el-message__content", ".el-notification__title", ".el-form-item__error"):
        loc = page.locator(sel)
        for i in range(min(loc.count(), 3)):
            try:
                text = (loc.nth(i).inner_text() or "").strip()
            except Exception:
                continue
            if text:
                hints.append(text)
    if hints:
        print(f"[导出弹窗] 页面提示: {hints}")
    print(f"[导出弹窗] 已存截图: {path}")
    return str(path)


def confirm_export(
    page: Page, dialog: Locator, *, require_notice: bool = False, timeout_s: int = 40
) -> None:
    """点右下角「导出」提交任务, 并等提交通知。

    require_notice=True 时等不到通知直接报错(产品表现必须确认落库, 否则导出中心永远等不到任务);
    Listing 保持 False, 只提示不中断。
    """
    btn = _first_visible(dialog.locator(f"xpath={CONFIRM_BTN}"))
    if btn is None:
        btn = _first_visible(page.locator("xpath=//button[normalize-space(.)='导出']"))
    if btn is None:
        raise RuntimeError("导出弹窗里没找到「导出」按钮")
    mark_visible_notices(page)  # 点之前就挂着的通知打标记, 后面一律不认
    safe_click(btn)
    print("[导出弹窗] 已点「导出」, 等提交通知...")

    if wait_submit_notice(page, timeout_s):
        print("[导出弹窗] 检测到「导出文件准备中」, 任务已提交")
        return

    shot = _save_failure_shot(page)
    if require_notice:
        raise RuntimeError(
            f"点「导出」后 {timeout_s}s 内没等到「导出文件准备中」通知, 任务可能没生成"
            + (f"; 已存截图 {shot}" if shot else "")
        )
    print(f"[导出弹窗] 提示: {timeout_s}s 内没等到提交通知, 继续(导出中心会兜底校验)")
