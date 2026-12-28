"""国家级联选择: ALL 勾「全选」, 否则 hover 展开父节点后逐个勾叶子, 最后点「确定」。

领星实测(2026-12-03):
- input[placeholder=国家 / 全部国家] → 外层 div.el-cascader
- 面板 div.el-cascader__dropdown > ul.el-cascader-menu__list > li.el-cascader-node
- 首项是「全选」节点; 父节点(北美洲/欧洲)是 hover 展开, 点文字/复选框会整组勾选
- 底部按钮「取消 / 确定」, 必须点确定才生效
"""

from __future__ import annotations

import re
import time
from collections.abc import Sequence

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PWTimeoutError

from lingxing_download import timing
from lingxing_download.config import ALL, COUNTRY_GROUP, country_aliases
from lingxing_download.ui.common import (
    XPATH,
    by_xpath,
    clickable,
    find_text,
    safe_click,
    save_html,
    visible,
)
from lingxing_download.ui.waits import cascader_panel, wait_idle


def find_country_trigger(page: Page) -> Locator:
    direct = by_xpath(page, "country_input")
    if direct is not None:
        return clickable(direct)
    el = find_text(page, ("国家", "全部国家"))
    return clickable(el)


def selected_tags(page: Page, scope: Locator | None = None) -> list[str]:
    """scope 给导出弹窗时, 只读弹窗内那个级联的标签(页面上还有另一个同名级联)。

    一次 evaluate 拿全部: 逐个 is_visible + inner_text 是 2N 次往返, 标签多时要 2 秒。
    """
    root = scope or page
    try:
        texts = root.locator(".el-cascader__tags .el-tag").evaluate_all(
            "els => els.filter(e => e.getClientRects().length > 0)"
            ".map(e => (e.innerText || '').replace(/\\s+/g, ' ').trim())"
            ".filter(Boolean)"
        )
    except Exception:
        return []
    return [text for text in texts if text][:60]


def countries_summary(page: Page, scope: Locator | None = None) -> str:
    try:
        root = scope or page
        tags = root.locator(".el-cascader__tags, .el-select__tags").first
        return re.sub(r"\s+", " ", (tags.inner_text() or "").strip())[:120]
    except Exception:
        return ""


def _country_trigger(page: Page, scope: Locator | None) -> Locator:
    """scope 为空时找页面上的国家筛选; 给了弹窗就只找弹窗里的那个。"""
    if scope is None:
        return find_country_trigger(page)
    inp = scope.locator("input[placeholder='全部国家'], input[placeholder='国家']").first
    if inp.count():
        return clickable(inp)
    return scope.locator(".el-cascader").first


def _node_by_label(panel: Locator, names: Sequence[str]) -> Locator | None:
    """在当前可见的列里按文案找节点; 多个别名合成一次查询(3 个别名分 3 次查是 3 倍往返)。"""
    pattern = re.compile("|".join(rf"^\s*{re.escape(name)}\s*$" for name in names))
    labels = panel.locator("span.cascader-item-label").filter(has_text=pattern)
    for i in range(min(labels.count(), 6)):
        label = labels.nth(i)
        if visible(label):
            return label.locator("xpath=ancestor::li[contains(@class,'el-cascader-node')]")
    return None


def _node_key(node: Locator, index: int) -> str:
    """父节点的稳定标识: 用 label 文本, 不用整行文本(展开后整行会带子列内容)。"""
    label = node.locator("span.cascader-item-label").first
    if label.count():
        try:
            text = (label.inner_text() or "").strip()
            if text:
                return text
        except Exception:
            pass
    return f"idx-{index}"


def _panel_nodes(panel: Locator) -> int:
    """面板里渲染出来的节点数; 读不到按 0 算。"""
    try:
        return panel.locator("li.el-cascader-node").count()
    except Exception:
        return 0


def _wait_panel_ready(page: Page, panel: Locator, timeout_s: float = 6.0) -> bool:
    """等面板把节点真的渲染出来。

    领星的面板容器先出现、节点是异步拉的: 容器一到就去查, 一个节点都查不到,
    19ms 就报「国家级联里没找到 US」——2026-12-11 09:35 listing_us 就是这么丢的
    (其它站点同一段代码慢了几百毫秒就没事, 纯竞态)。所以这里等节点数连续两次相同。
    """
    deadline = time.time() + timeout_s
    last = -1
    stable = 0
    while time.time() < deadline:
        count = _panel_nodes(panel)
        if count > 0 and count == last:
            stable += 1
            if stable >= 2:
                return True
        else:
            last = count
            stable = 0
        page.wait_for_timeout(200)
    return _panel_nodes(panel) > 0


def _reopen_panel(page: Page, scope: Locator | None, fallback: Locator) -> Locator:
    """面板没内容/被关掉时, 点触发器重开一次; 打不开就沿用旧面板。

    不按 Esc: 产品表现的国家级联在导出弹窗里, Esc 会把整个弹窗关掉。
    """
    for _ in range(2):
        safe_click(_country_trigger(page, scope))
        page.wait_for_timeout(400)
        try:
            panel = cascader_panel(page, timeout=4000)
        except TimeoutError:
            continue
        if _wait_panel_ready(page, panel, 3.0):
            return panel
    return fallback


def _node_by_text(panel: Locator, names: Sequence[str]) -> Locator | None:
    """筛选后有的版本把文案挂在整行上, 按整行精确匹配兜底。"""
    pattern = re.compile("|".join(rf"^\s*{re.escape(name)}\s*$" for name in names))
    nodes = panel.locator("li.el-cascader-node").filter(has_text=pattern)
    for i in range(min(nodes.count(), 6)):
        node = nodes.nth(i)
        if visible(node):
            return node
    return None


def _search_select(page: Page, scope: Locator | None, names: Sequence[str]) -> bool:
    """在国家级联输入框里打字筛选, 一次点中叶子; 不适用就返回 False 走 hover 老路。

    领星的级联是 filterable 的: 输入「美国」, 列表只剩「美国」一个叶子, 点它 + 确定即可。
    比 hover 父节点再等子列渲染快得多(7~8s → 1s 内), 也不用赌面板渲染完没有。
    """
    root = scope or page
    inp = root.locator("input[placeholder='国家'], input[placeholder='全部国家']").first
    if not inp.count():
        return False
    try:
        if inp.get_attribute("readonly") is not None:
            return False
        safe_click(clickable(inp))
        page.wait_for_timeout(150)
        inp.fill("")
        inp.type(names[0], delay=40)
    except Exception:
        return False

    node = None
    deadline = time.time() + 2.5
    while time.time() < deadline:
        try:
            panel = cascader_panel(page, timeout=1000)
        except TimeoutError:
            return False
        node = _node_by_label(panel, names) or _node_by_text(panel, names)
        if node is not None:
            break
        page.wait_for_timeout(200)
    if node is None:
        try:
            inp.fill("")  # 清掉筛选词, 免得老路在过滤后的树上找不到节点
        except Exception:
            pass
        return False

    changed = _toggle_node(page, node)
    try:
        inp.fill("")
        page.wait_for_timeout(120)
    except Exception:
        pass
    print(f"[国家] 搜索命中「{names[0]}」{'已勾选' if changed else ', 本来已勾选'}")
    return True


def _resolve_node(
    page: Page, panel: Locator, names: Sequence[str], *, group: str | None = None
) -> Locator | None:
    """在面板里找目标国家节点: 当前可见列 → 按分组直接展开 → 逐个 hover 全遍历兜底。

    不能用「列数变多」判断展开成功 —— hover 另一个父节点(北美洲↔欧洲)时后续列是被
    **替换**的, 列数不变, 靠列数会漏掉欧洲那一整组。所以每次 hover 后直接查目标 label。

    只 hover 不点箭头: 点箭头会把整个父节点分组勾上, 取消父节点又会连已勾好的子项一起取消。
    """
    node = _node_by_label(panel, names)
    if node is not None:
        return node

    # 已知分组就先展开那一组: 全遍历最多要 hover 9 个父节点, 每个 350ms + 一次查询
    if group:
        parent = _node_by_label(panel, (group,))
        if parent is not None:
            parent.hover()
            page.wait_for_timeout(350)
            node = _node_by_label(panel, names)
            if node is not None:
                return node

    tried: set[str] = set()
    for _ in range(3):  # 最多下钻 3 层
        parents = panel.locator("li.el-cascader-node[aria-haspopup='true']")
        pending = False
        for i in range(parents.count()):
            parent = parents.nth(i)
            if not visible(parent):
                continue
            key = _node_key(parent, i)
            if key in tried:
                continue
            tried.add(key)
            pending = True

            parent.hover()
            page.wait_for_timeout(400)
            node = _node_by_label(panel, names)
            if node is not None:
                return node
        if not pending:
            break
    return None


def _toggle_node(page: Page, node: Locator) -> bool:
    box = node.locator("input[type='checkbox']").first
    if box.count() and box.is_checked():
        return False
    label = node.locator("label.el-checkbox").first
    safe_click(label if label.count() else node)
    page.wait_for_timeout(200)
    return True


def select_countries(
    page: Page,
    codes: Sequence[str] | str,
    *,
    log=print,
    task: str = "",
    scope: Locator | None = None,
) -> None:
    """打开国家级联: ALL 勾「全选」, 否则逐个勾指定国家, 最后点「确定」。

    scope 给导出弹窗时操作弹窗内的级联(产品表现走「先点导出再在弹窗里配」)。
    """
    # 重置/上一步的查询可能刚盖上一层 loading 遮罩, 遮罩在时点触发器会点不动,
    # 靠 safe_click 重试要白等 3~6 秒, 这里先等遮罩消失
    wait_idle(page)
    with timing.timed("国家-打开面板"):
        safe_click(_country_trigger(page, scope))
        try:
            panel = cascader_panel(page, timeout=6000)
        except TimeoutError:
            # 容器点击没生效时, 直接 force 点输入框再等一次
            root = scope or page
            inp = root.locator(XPATH["country_input"]).first
            if inp.count():
                inp.click(force=True)
                page.wait_for_timeout(500)
            panel = cascader_panel(page)
    with timing.timed("国家-存面板HTML"):
        save_html(panel, f"cascader_{task or 'panel'}")

    if not _wait_panel_ready(page, panel):
        log("[国家] 面板打开了但没渲染出节点, 重开一次")
        panel = _reopen_panel(page, scope, panel)
        if not _wait_panel_ready(page, panel, 4.0):
            raise RuntimeError("国家级联面板里一个节点都没有(面板没加载出来), 无法选国家")

    if codes == ALL:
        with timing.timed("国家-勾选"):
            node = _node_by_label(panel, ("全选",))
            if node is None:
                raise RuntimeError("国家级联里没找到「全选」节点")
            _toggle_node(page, node)
        log("[国家] 全选")
    else:
        for code in codes:  # type: ignore[union-attr]
            names = country_aliases(code)
            with timing.timed("国家-搜索选择"):
                if _search_select(page, scope, names):
                    continue
            with timing.timed("国家-定位节点"):
                node = _resolve_node(page, panel, names, group=COUNTRY_GROUP.get(code))
            if node is None:
                # 面板被上一次 hover 关掉了, 或节点还在加载: 重开一次再找, 不直接判失败
                log(f"[国家] 面板里没找到 {code}, 重开面板再找一次")
                panel = _reopen_panel(page, scope, panel)
                with timing.timed("国家-定位节点(重开)"):
                    node = _resolve_node(page, panel, names, group=COUNTRY_GROUP.get(code))
            if node is None:
                raise RuntimeError(
                    f"国家级联里没找到 {code}({'/'.join(names)}) —— 看 logs/cascader_*.html"
                )
            with timing.timed("国家-勾选"):
                changed = _toggle_node(page, node)
            log(f"[国家] {code} {'已勾选' if changed else '本来已勾选'}")

    with timing.timed("国家-确认"):
        try:
            confirm = panel.locator("xpath=.//button[normalize-space(.)='确定']").last
            if confirm.count():
                safe_click(confirm)
            else:
                safe_click(find_text(page, ("确定",), scope=panel))
        except (PWTimeoutError, TimeoutError):
            page.keyboard.press("Escape")
        page.wait_for_timeout(500)

    with timing.timed("国家-读标签校验"):
        tags = selected_tags(page, scope)
        summary = " / ".join(tags) or countries_summary(page, scope)
        log(f"[国家] 选择结果: {summary or '(读不到标签)'}")
        if codes != ALL:
            verify_countries(page, codes, tags)


def verify_countries(page: Page, codes: Sequence[str], tags: list[str]) -> None:
    """校验选中国家数量/名称; 选多了直接报错, 不带着错范围去导出。"""
    if not tags:
        print("[国家] 读不到已选标签, 跳过校验(请在页面上确认)")
        return

    count = 0
    visible_tags: list[str] = []
    for tag in tags:
        folded = re.fullmatch(r"\+(\d+)", tag)
        if folded:
            count += int(folded.group(1))
        else:
            count += 1
            visible_tags.append(tag)

    expected = len(codes)
    if count != expected:
        raise RuntimeError(
            f"国家选多了/选少了: 期望 {expected} 个 {list(codes)}, "
            f"实际 {count} 个, 标签: {' / '.join(tags)}"
        )
    for tag in visible_tags:
        if not any(alias in tag for code in codes for alias in country_aliases(code)):
            raise RuntimeError(f"国家不符: 标签 {tag!r} 不在期望 {list(codes)} 里")
