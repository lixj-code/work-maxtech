"""导出中心(下载中心): 记录编号 → 等本批全部生成 → 按提交顺序下载并重命名。

实测列(2026-12-03):
    编号 | 报告名称 | 报告日期范围 | 添加时间 | 生成时间 | 类型 | 状态 | 操作
状态: 「处理中，当前任务耗时较长，耐心等待2分钟」/「已完成」; 完成后操作列出现「下载」。

报告名称会重复(两次 Listing 都叫 Listing20261203), 所以只认编号:
- 本批识别: 建任务前快照一次已有编号, 之后新出现的编号 = 本批(差集), 不看时间/时区/列顺序
  快照拿不到时才退回「添加时间 >= 本次开始时间」
- 任务配对: 同类任务内部按 编号 升序(=创建顺序) 与提交顺序一一对应(页面是倒序, 必须排一次);
  哪一类数量不齐就那一类不下, 避免「内容是 A、文件名是 B」
- 编号写进 logs/tasks_*.json 和结果表, 回头可人工按编号再下载

认不出来时的排查/兜底: diagnose()(CLI --center-dump)、download_by_ids()(CLI --download-ids)。
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PWTimeoutError

from lingxing_download import timing
from lingxing_download.config import ALL, DOWNLOAD_CENTER_URL, LOG_DIR, Task
from lingxing_download.ui import safe_click, visible, wait_idle

TIME_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})[ T](\d{2}:\d{2}(?::\d{2})?)")

HEADER_ALIASES = {
    "id": ("编号",),
    "name": ("报告名称", "文件名", "任务名称"),
    "added": ("添加时间", "创建时间"),
    "status": ("状态",),
}

# 实测(2026-12-03): 导出中心是 vxe-table, 不是 el-table; 没有 table tbody tr 以外的 el 类名
ROW_SELECTORS = (
    ".vxe-table--body tr.vxe-body--row",
    "table.vxe-table--body tbody tr",
    ".el-table__body-wrapper tr.el-table__row",
    ".el-table__row",
    "table tbody tr",
)
HEADER_SELECTORS = (
    ".vxe-table--header th",
    ".el-table__header-wrapper th",
    ".el-table__header th",
    "table thead th",
)

READY_WORDS = ("已完成", "可下载", "生成成功", "导出成功")
PENDING_WORDS = ("处理中", "生成中", "排队", "等待", "导出中", "未完成")
FAILED_WORDS = ("失败", "异常")

# 导出中心右上角有表格刷新按钮(和导出图标同一排): 点它只重新拉表格数据, 不重载整页资源。
# 从精确到宽松排列; 全都没命中就退回整页 goto, 保证轮询不会卡死。
REFRESH_SEL = (
    "xpath=//i[contains(@class,'lx_refresh')]",
    "xpath=//i[contains(@class,'iconfont') and contains(@class,'refresh')]",
    "xpath=//div[contains(@class,'vxe-toolbar')]//i[contains(@class,'refresh')]",
    "xpath=//*[@title='刷新' or @aria-label='刷新']",
    "xpath=//button[normalize-space(.)='刷新']",
)


@dataclass
class TaskRow:
    task_id: str
    name: str
    status: str  # ready / pending / failed / unknown
    added: dt.datetime | None
    text: str


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _parse_time(text: str) -> dt.datetime | None:
    match = TIME_RE.search(text)
    if not match:
        return None
    raw = f"{match.group(1)} {match.group(2)}"
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(raw, fmt)
        except ValueError:
            continue
    return None


def _classify(text: str) -> str:
    if any(word in text for word in FAILED_WORDS):
        return "failed"
    if any(word in text for word in READY_WORDS):
        return "ready"
    if any(word in text for word in PENDING_WORDS):
        return "pending"
    return "unknown"


def _row_elements(page: Page) -> Locator:
    for sel in ROW_SELECTORS:
        loc = page.locator(sel)
        if loc.count():
            return loc
    return page.locator("tr")


def _wait_rows(page: Page, timeout_ms: int = 30000) -> bool:
    """等表格首行出现。vxe-table 异步渲染, goto 完立刻扫会稳定得到 0 行。"""
    try:
        page.locator(", ".join(ROW_SELECTORS)).first.wait_for(state="visible", timeout=timeout_ms)
        return True
    except PWTimeoutError:
        return False


def _refresh_center(page: Page, url: str) -> str:
    """刷新导出中心列表: 优先点页面自带刷新按钮, 点不到再整页 goto。

    返回值只用于日志("按钮"/"整页刷新"), 首次跑批据此确认按钮定位是否命中。
    """
    for sel in REFRESH_SEL:
        loc = page.locator(sel)
        for i in range(min(loc.count(), 6)):
            el = loc.nth(i)
            if visible(el):
                safe_click(el)
                wait_idle(page)
                _wait_rows(page)
                return "按钮"
    page.goto(url, wait_until="domcontentloaded")
    wait_idle(page)
    _wait_rows(page)
    return "整页刷新"


def _header_map(page: Page) -> dict[str, int]:
    mapping: dict[str, int] = {}
    for sel in HEADER_SELECTORS:
        heads = page.locator(sel)
        if not heads.count():
            continue
        for i in range(min(heads.count(), 30)):
            text = _clean(heads.nth(i).inner_text())
            for key, aliases in HEADER_ALIASES.items():
                if key not in mapping and any(alias in text for alias in aliases):
                    mapping[key] = i
        if mapping:
            break
    return mapping


def _cell_text(row: Locator, index: int | None) -> str:
    if index is None:
        return ""
    cells = row.locator("td")
    if index >= cells.count():
        return ""
    try:
        return _clean(cells.nth(index).inner_text())
    except Exception:
        return ""


def _scan(page: Page) -> tuple[dict[str, int], list[TaskRow], int]:
    """扫一遍列表: (表头映射, 有效行, 原始行数)。原始行数用于诊断定位器是否命中。"""
    header = _header_map(page)
    loc = _row_elements(page)
    raw = loc.count()
    rows: list[TaskRow] = []
    for i in range(raw):
        row = loc.nth(i)
        if not visible(row):
            continue
        try:
            text = _clean(row.inner_text())
        except Exception:
            continue
        if not text:
            continue
        task_id = _cell_text(row, header.get("id")) or text[:40]
        name = _cell_text(row, header.get("name")) or text[:80]
        added_text = _cell_text(row, header.get("added"))
        status_text = _cell_text(row, header.get("status")) or text
        rows.append(
            TaskRow(
                task_id=task_id,
                name=name,
                status=_classify(status_text),
                added=_parse_time(added_text) or _parse_time(text),
                text=text,
            )
        )
    return header, rows, raw


def _sort_by_id(rows: list[TaskRow]) -> list[TaskRow]:
    """编号升序 = 提交顺序; 有解析不出的编号就放弃排序(保持页面顺序)。"""
    if rows and all(row.task_id.isdigit() for row in rows):
        return sorted(rows, key=lambda row: int(row.task_id))
    return rows


def _pick(
    rows: list[TaskRow],
    expected: int,
    since: dt.datetime,
    known_ids: set[str] | None = None,
) -> list[TaskRow]:
    """挑出本批任务, 按编号升序返回(= 提交顺序)。

    首选「编号差集」: 建任务之前快照到的编号之外的数字编号行就是本批。不依赖时间解析,
    不受时区/列顺序/页面倒序影响。差集为空再退回「添加时间 >= since」。
    """
    if known_ids:
        fresh = [row for row in rows if row.task_id.isdigit() and row.task_id not in known_ids]
        if fresh:
            fresh = _sort_by_id(fresh)
            return fresh[-expected:]

    timed = [(row, row.added) for row in rows if row.added is not None]
    matched = [row for row, added in timed if added >= since] if timed else list(rows)
    numeric = bool(matched) and all(row.task_id.isdigit() for row in matched)
    if numeric:
        matched = _sort_by_id(matched)
        if len(matched) > expected:
            matched = matched[-expected:]  # 编号最大 = 最后提交的
    else:
        matched = matched[:expected]  # 列表按添加时间倒序, 前 N 条就是最新的
    return matched


def _collect(
    page: Page,
    expected: int,
    since: dt.datetime,
    known_ids: set[str] | None = None,
) -> list[TaskRow]:
    _, rows, _ = _scan(page)
    return _pick(rows, expected, since, known_ids)


def _rows_dump(header: dict[str, int], rows: list[TaskRow], limit: int = 20) -> str:
    lines = [f"表头映射: {header or '(没匹配到表头)'}"]
    for row in rows[:limit]:
        lines.append(
            f"- 编号={row.task_id!r} 名称={row.name!r} 添加={row.added} "
            f"状态={row.status} 行文本={row.text[:100]!r}"
        )
    if len(rows) > limit:
        lines.append(f"... 还有 {len(rows) - limit} 行")
    return "\n".join(lines) if rows else "(一行有效行都没有)"


def diagnose(page: Page, url: str | None = DOWNLOAD_CENTER_URL) -> str:
    """打印导出中心真实结构, 用于排查「明明有任务却识别成 0 条」。"""
    waited = "未等待"
    if url:
        page.goto(url, wait_until="domcontentloaded")
        wait_idle(page)
        waited = "首行已出现" if _wait_rows(page) else "等首行超时 30s"
    header, rows, raw = _scan(page)
    head = page.locator("th")
    heads = [_clean(head.nth(i).inner_text()) for i in range(min(head.count(), 20))]
    return "\n".join(
        [
            f"URL: {page.url}",
            f"等待: {waited}",
            f"表头文案: {heads}",
            f"行: 原始 {raw} 条 / 有效 {len(rows)} 条",
            _rows_dump(header, rows),
        ]
    )


def snapshot_ids(page: Page, url: str = DOWNLOAD_CENTER_URL) -> set[str]:
    """建任务之前抓一次「已存在的编号」, 之后按差集认本批任务。"""
    page.goto(url, wait_until="domcontentloaded")
    wait_idle(page)
    if not _wait_rows(page):
        print("[导出中心] 快照: 等首行超时(可能列表为空或结构变了)")
    _, rows, raw = _scan(page)
    ids = {row.task_id for row in rows if row.task_id.isdigit()}
    print(f"[导出中心] 建任务前快照: 行 {raw} 条, 已有编号 {len(ids)} 个")
    return ids


def wait_ready(
    page: Page,
    *,
    expected: int,
    since: dt.datetime,
    known_ids: set[str] | None = None,
    url: str = DOWNLOAD_CENTER_URL,
    timeout_s: int = 1800,
    interval_s: int = 15,
) -> list[TaskRow]:
    """轮询到本批任务全部生成成功; 有失败的任务直接报错。

    known_ids 是建任务前的编号快照; 给了就按差集认本批, 不给才退回时间过滤。
    """
    deadline = dt.datetime.now().timestamp() + timeout_s
    last_sig: tuple[int, ...] | None = None
    round_no = 0

    # 首轮整页打开一次; 之后每轮只点刷新按钮重新拉数据, 不再整页跳转
    page.goto(url, wait_until="domcontentloaded")
    wait_idle(page)
    if not _wait_rows(page):
        print("[导出中心] 等首行超时 30s(列表可能为空或结构变了)")

    while True:
        round_no += 1
        with timing.timed(f"轮询第 {round_no} 轮"):
            if round_no > 1:
                mode = _refresh_center(page, url)
                if round_no == 2:
                    print(f"[导出中心] 后续轮询刷新方式: {mode}")
            header, rows, raw = _scan(page)
            picked = _pick(rows, expected, since, known_ids)
        ready = [row for row in picked if row.status == "ready"]
        failed = [row for row in picked if row.status == "failed"]
        print(
            f"[导出中心] 第 {round_no} 轮: 列表 {raw} 行/有效 {len(rows)} 行 → "
            f"本批 {len(picked)}/{expected} 条, 就绪 {len(ready)}, 失败 {len(failed)}"
        )

        # 只在本批任务/状态变化时 dump 明细; 本批还没出现时只给前 5 行参考,
        # 否则每隔 15 秒把几十行历史任务全刷一遍
        sig = (len(picked), len(ready), len(failed))
        if sig == last_sig and round_no % 15 == 0:
            # 状态长时间不变时给一条进度: 一眼看出是「哪几个还没生成」,
            # 而不是只看到「就绪 2」然后干等
            waiting = [row for row in picked if row.status != "ready"]
            detail = ", ".join(f"{row.task_id}({row.status})" for row in waiting)
            print(f"[导出中心] 仍在生成: {detail or '(无)'}")
        if sig != last_sig:
            print(_rows_dump(header, picked or rows[:5]))
            last_sig = sig

        if failed:
            detail = "\n".join(f"- {row.task_id} {row.name} {row.text[:80]}" for row in failed)
            raise RuntimeError(f"有导出任务生成失败:\n{detail}")
        if len(picked) >= expected and len(ready) >= expected:
            return picked
        if dt.datetime.now().timestamp() >= deadline:
            pending = [row for row in picked if row.status != "ready"]
            if ready:
                # 领星偶发单个任务卡住几十分钟。已就绪的不该陪它一起失败:
                # 先把就绪的下下来, 未就绪的在下载阶段记为「未生成」
                print(
                    f"[导出中心] 超时 {timeout_s}s: 本批 {len(ready)}/{expected} 已就绪, "
                    "先下载已就绪的; 未生成: " + ", ".join(row.task_id for row in pending)
                )
                return picked
            detail = "\n".join(f"- {row.task_id} {row.name} {row.status}" for row in rows)
            raise TimeoutError(
                f"等导出任务超时({timeout_s}s), 本批 0/{expected} 条就绪。\n"
                f"当前列表:\n{detail}\n"
                f"排查: python lingxing_download/main.py --center-dump; "
                f'已生成的可按编号直接下: --download-ids "任务名=编号"'
            )
        page.wait_for_timeout(interval_s * 1000)


def pick_new(
    page: Page,
    *,
    expected: int,
    since: dt.datetime,
    known_ids: set[str] | None = None,
    url: str = DOWNLOAD_CENTER_URL,
    attempts: int = 3,
    interval_s: int = 5,
) -> list[TaskRow]:
    """只建任务(--submit-only)时认领本批编号: 不等生成, 只等编号出现在列表里。

    新行偶尔晚几秒才渲染, 所以最多扫 attempts 次; 认不满也照实返回, 由调用方记为「没认到编号」。
    """
    page.goto(url, wait_until="domcontentloaded")
    wait_idle(page)
    if not _wait_rows(page):
        print("[导出中心] 认领编号: 等首行超时(列表可能为空或结构变了)")
    picked: list[TaskRow] = []
    for attempt in range(1, attempts + 1):
        _, rows, raw = _scan(page)
        picked = _pick(rows, expected, since, known_ids)
        if len(picked) >= expected:
            return picked
        print(f"[导出中心] 第 {attempt} 次认领: 列表 {raw} 行, 本批 {len(picked)}/{expected}")
        if attempt < attempts:
            page.wait_for_timeout(interval_s * 1000)
            _refresh_center(page, url)
    return picked


def _safe_name(text: str) -> str:
    name = re.sub(r"[\\/:*?\"<>|]+", "_", text).strip()
    return name or "export"


def unique_path(directory: Path, filename: str) -> Path:
    target = Path(directory) / _safe_name(filename)
    if not target.exists():
        return target
    for i in range(1, 1000):
        candidate = target.with_name(f"{target.stem}({i}){target.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"同名文件太多: {target}")


def _locate_row(page: Page, task_id: str) -> Locator | None:
    """按编号找行: 编号可能不在第一列, 所以匹配任意 td, 再退回整行文本包含。"""
    if task_id.isdigit():
        loc = page.locator(f"xpath=//tr[td[normalize-space(.)='{task_id}']]")
        for i in range(min(loc.count(), 5)):
            row = loc.nth(i)
            if visible(row):
                return row
    rows = _row_elements(page)
    for i in range(rows.count()):
        row = rows.nth(i)
        if visible(row) and task_id in _clean(row.inner_text()):
            return row
    return None


def _result(
    task: str, task_id: str, name: str, status: str, path: str = "", note: str = ""
) -> dict[str, str]:
    return {
        "任务": task,
        "编号": task_id,
        "报告名称": name,
        "状态": status,
        "文件": path,
        "说明": note,
    }


def _save_download(
    page: Page,
    row: Locator,
    *,
    task: str,
    task_id: str,
    name: str,
    filename: str,
    download_dir: Path,
) -> dict[str, str]:
    """点这一行的「下载」并落盘; 失败也返回结果行, 不抛异常(单个失败不影响其它任务)。"""
    try:
        link = row.locator("xpath=.//*[normalize-space(.)='下载']").first
        if not link.count() or not visible(link):
            raise RuntimeError("这一行没有可点的「下载」")
        with page.expect_download(timeout=180000) as pending:
            safe_click(link)
        download = pending.value
        suggested = Path(download.suggested_filename or "export.xlsx")
        target = unique_path(download_dir, f"{filename}{suggested.suffix}")
        download.save_as(str(target))
        return _result(task, task_id, name, "已下载", str(target))
    except Exception as exc:
        return _result(task, task_id, name, "失败", note=f"{type(exc).__name__}: {exc}")


def _task_spec(task: Task) -> dict[str, object]:
    """写进 manifest 的任务配置。

    补下载时要靠它重建 Task —— 文件名(产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU)
    取决于 page/dim/granularity/countries, 光有任务名算不出来。
    """
    return {
        "page": task.page,
        "countries": list(task.countries) if isinstance(task.countries, tuple) else task.countries,
        "dim": task.dim,
        "currency": task.currency,
        "granularity": task.granularity,
        "display": task.display,
        "metric": task.metric,
        "use_date_range": task.use_date_range,
        # 多区间导出时每份任务各带自己的窗口, 补下载要按它重建同一个文件名
        "start": task.start.isoformat() if task.start else None,
        "end": task.end.isoformat() if task.end else None,
    }


def _spec_to_task(name: str, spec: dict) -> Task:
    countries = spec.get("countries", ALL)
    return Task(
        name=name,
        page=spec.get("page", "listing"),
        countries=tuple(countries) if isinstance(countries, list) else countries,
        dim=spec.get("dim"),
        currency=spec.get("currency"),
        granularity=spec.get("granularity"),
        display=spec.get("display"),
        metric=spec.get("metric"),
        use_date_range=bool(spec.get("use_date_range")),
        start=_parse_day(spec.get("start")),
        end=_parse_day(spec.get("end")),
    )


def _parse_day(value: str | None) -> dt.date | None:
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _write_manifest(
    results: list[dict[str, str]],
    *,
    tasks: list[Task] | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> Path:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    manifest = LOG_DIR / f"tasks_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    payload = {
        "生成时间": f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}",
        "日期范围": {
            "start": start.isoformat() if start else None,
            "end": end.isoformat() if end else None,
        },
        "任务配置": {task.name: _task_spec(task) for task in tasks or []},
        "结果": results,
    }
    manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def write_manifest(
    results: list[dict[str, str]],
    *,
    tasks: list[Task] | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> Path:
    """把结果落成 tasks_*.json; 对外公开, 让 runner 能把「建任务失败」的条目补进去。"""
    return _write_manifest(results, tasks=tasks, start=start, end=end)


def read_manifest(
    path: Path,
) -> tuple[list[dict[str, str]], dict[str, Task], dt.date | None, dt.date | None]:
    """读 tasks_*.json → (结果, 任务名→Task, 起始日, 结束日)。

    早期文件只有结果列表, 没有日期/任务配置, 这里一并兼容(补下载时文件名会退回报告名称)。
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data, {}, None, None
    span = data.get("日期范围") or {}
    specs = data.get("任务配置") or {}
    tasks = {name: _spec_to_task(name, spec) for name, spec in specs.items()}
    return data.get("结果") or [], tasks, _parse_day(span.get("start")), _parse_day(span.get("end"))


def _row_kind(row: TaskRow) -> str:
    """报告名称里能看出任务类型: Listing / 产品表现 / 销量统计; 看不出来就是 unknown。

    名称里不带站点和维度(两次 Listing 都叫 Listing20261203), 所以类型只能用来分组,
    不能用来逐条配对。
    """
    name = (row.name or "").strip().lower()
    if "listing" in name:
        return "listing"
    if "销量统计" in name:
        return "sales_stat"
    if "产品表现" in name:
        return "performance"
    return "unknown"


def _pair_by_time(
    tasks: list[Task],
    rows: list[TaskRow],
    submitted_at: dict[str, dt.datetime],
    tolerance_s: int = 180,
) -> tuple[dict[str, TaskRow], list[Task], list[TaskRow]]:
    """同类数量对不齐时的兜底: 按「任务提交时刻 ↔ 行添加时间」最近邻配对。

    同一类里报告名称完全一样(Listing20261211), 行数比任务少一条就说明有一条导出压根
    没进导出中心。整组丢掉会把其余 4 条也连累成「没编号」, 补下载就永远补不回来
    (2026-12-11 运营表丢的 5 条 Listing 就是这样)。这里只配「提交后不久就出现」的行,
    超过容差或抢同一行的都不配 —— 宁可少认一条, 也不错位。
    """
    candidates: list[tuple[float, Task, TaskRow]] = []
    for task in tasks:
        stamp = submitted_at.get(task.name)
        if stamp is None:
            continue
        for row in rows:
            if row.added is None:
                continue
            delta = abs((row.added - stamp).total_seconds())
            if delta <= tolerance_s:
                candidates.append((delta, task, row))

    pairs: dict[str, TaskRow] = {}
    used: set[str] = set()
    for _delta, task, row in sorted(candidates, key=lambda item: item[0]):
        if task.name in pairs or row.task_id in used:
            continue
        pairs[task.name] = row
        used.add(row.task_id)

    unmatched = [task for task in tasks if task.name not in pairs]
    leftover = [row for row in rows if row.task_id not in used]
    return pairs, unmatched, leftover


def _align_rows(
    rows: list[TaskRow],
    tasks: list[Task],
    submitted_at: dict[str, dt.datetime] | None = None,
) -> tuple[dict[str, TaskRow], list[Task], list[TaskRow]]:
    """本批行 → 任务 的配对, 返回 (任务名→行, 没配上的任务, 没配上的行)。

    编号升序 = 提交顺序, 但这只在同一类任务内部成立: Listing 和产品表现混在一起时,
    编号顺序不保证跟提交顺序一致。按错顺序配对会把 A 的内容存成 B 的文件名, 而关系表
    是按文件名认来源的, 错一次就污染下游。所以:
    - 类型全都能认出来 → 同类内部配对, 哪一类数量不齐就那一类不下
    - 有行认不出类型   → 退回整体按提交顺序配对(和加入本函数之前一样), 只打警告
    """
    if any(_row_kind(row) == "unknown" for row in rows):
        if len(rows) == len(tasks):
            print("[配对] 有行的报告名称看不出类型, 按提交顺序整体配对, 请核对结果")
            return {task.name: row for task, row in zip(tasks, rows, strict=True)}, [], []
        return {}, list(tasks), list(rows)

    known = {task.page for task in tasks}
    by_kind_rows: dict[str, list[TaskRow]] = {}
    for row in rows:
        if _row_kind(row) in known:
            by_kind_rows.setdefault(_row_kind(row), []).append(row)
    leftover: list[TaskRow] = [row for row in rows if _row_kind(row) not in known]

    pairs: dict[str, TaskRow] = {}
    unmatched: list[Task] = []
    for kind in sorted(known):
        group_tasks = [task for task in tasks if task.page == kind]
        group_rows = by_kind_rows.get(kind, [])
        if len(group_rows) != len(group_tasks):
            if submitted_at:
                # 有提交时刻就按时间配对: 少一条只丢那一条, 不把整组一起丢掉
                time_pairs, time_left, time_extra = _pair_by_time(
                    group_tasks, group_rows, submitted_at
                )
                if time_pairs:
                    print(
                        f"[配对] {kind} 类提交 {len(group_tasks)} 条, 导出中心只有 "
                        f"{len(group_rows)} 条; 按提交时刻配上 {len(time_pairs)} 条, "
                        "没配上的(导出没落库, 需要重建): "
                        f"{', '.join(task.name for task in time_left) or '(无)'}"
                    )
                    pairs.update(time_pairs)
                    unmatched.extend(time_left)
                    leftover.extend(time_extra)
                    continue
            print(
                f"[配对] {kind} 类提交 {len(group_tasks)} 条, 导出中心认到 {len(group_rows)} 条, "
                "这一组不下(排不准, 下了会错位)"
            )
            unmatched.extend(group_tasks)
            if len(group_rows) > len(group_tasks):
                leftover.extend(group_rows)
            continue
        pairs.update({task.name: row for task, row in zip(group_tasks, group_rows, strict=True)})

    return pairs, unmatched, leftover


def claim_rows(
    page: Page,
    tasks: list[Task],
    *,
    submitted_at: dict[str, dt.datetime] | None = None,
    known_ids: set[str] | None = None,
    since: dt.datetime | None = None,
    interval_s: int = 5,
    url: str = DOWNLOAD_CENTER_URL,
) -> dict[str, TaskRow]:
    """刚提交的一批任务 → (任务名 → 行)。批内重建时复用, 少一条只丢那一条。"""
    since = since or dt.datetime.now() - dt.timedelta(seconds=60)
    rows = pick_new(
        page, expected=len(tasks), since=since, known_ids=known_ids, interval_s=interval_s
    )
    pairs, unmatched, leftover = _align_rows(rows, tasks, submitted_at)
    for task in unmatched:
        print(f"[认领] {task.name} 没认到编号")
    for row in leftover:
        print(f"[认领] 多出来的行: {row.task_id} {row.name}")
    return pairs


def record_submitted(
    tasks: list[Task],
    rows: list[TaskRow],
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    submitted_at: dict[str, dt.datetime] | None = None,
) -> tuple[list[dict[str, str]], Path]:
    """只建任务(--submit-only)后落清单: 任务名 → 编号, 供之后 --from-manifest 补下载。

    配对同 download_all(见 _align_rows): 认不齐的那一组宁可留空, 也不把别人的编号写进
    清单, 否则补下载会按错编号拿到错内容。
    """
    pairs, _unmatched, leftover = _align_rows(rows, tasks, submitted_at)
    results: list[dict[str, str]] = []
    for task in tasks:
        info = pairs.get(task.name)
        if info is None:
            results.append(
                _result(
                    task.name,
                    "",
                    "",
                    "未生成",
                    note="导出中心没有这一条的行(导出没落库), 需要重建任务",
                )
            )
        else:
            results.append(_result(task.name, info.task_id, info.name, "已提交", note="等待生成"))
    for row in leftover:
        print(f"[配对] 多出来的行: 编号 {row.task_id} {row.name}, 没有对应任务, 未写入清单")
    return results, _write_manifest(results, tasks=tasks, start=start, end=end)


def _merge_results(old: list[dict[str, str]], fresh: list[dict[str, str]]) -> list[dict[str, str]]:
    """用新结果替换旧结果: 先按 (任务, 编号) 认, 再按任务名认「原来没编号、这次补上了」。

    清单里已下载的条目不会丢; 重建成功的那条会顶掉原来「没认到编号」的空记录,
    否则同一个任务会在清单里留两行(一行空编号、一行有编号)。
    """
    by_key = {(item.get("任务"), item.get("编号")): item for item in fresh}
    by_task = {item.get("任务"): item for item in fresh if item.get("编号")}
    merged: list[dict[str, str]] = []
    for item in old:
        task = item.get("任务")
        # 原来「没认到编号」的空记录, 这次重建认到了编号: 用新记录顶掉, 别留两行
        if not item.get("编号") and task in by_task:
            rebuilt = by_task.pop(task)
            # 同一条也可能还挂在 by_key 里, 一起摘掉, 免得末尾补回来重复一行
            by_key.pop((rebuilt.get("任务"), rebuilt.get("编号")), None)
            merged.append(rebuilt)
            continue
        merged.append(by_key.pop((task, item.get("编号")), item))
    merged.extend(by_key.values())
    return merged


def rebuild_missing_tasks(
    page: Page,
    missing: list[dict[str, str]],
    tasks: dict[str, Task],
    download_dir: Path,
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    url: str = DOWNLOAD_CENTER_URL,
) -> list[dict[str, str]]:
    """清单里没编号的条目: 按清单里的任务配置重建一次, 认到编号就顺手下载。

    为什么非得重建: 编号只在建任务那一刻能认 —— 报告名称不带站点(Listing 全叫
    Listing20261211), 事后没有可靠依据把行分给哪个站点。所以认领时漏掉的那条,
    只能重建, 不能猜。
    """
    from lingxing_download.pages import build_exporter  # 避免模块级互相 import

    todo = [item for item in missing if item.get("任务") in tasks]
    if not todo:
        print("[重建] 清单里没有可重建的任务配置, 跳过")
        return []

    known_ids = snapshot_ids(page, url)
    since = dt.datetime.now() - dt.timedelta(seconds=60)
    submit_at: dict[str, dt.datetime] = {}
    submitted: list[Task] = []
    results: list[dict[str, str]] = []
    opened: set[str] = set()

    for item in todo:
        label = item.get("任务") or ""
        task = tasks[label]
        exporter = build_exporter(page, task, start=task.start or start, end=task.end or end)
        page_ready = exporter.page_key in opened
        opened.add(exporter.page_key)
        print(f"[重建] {label} 重新提交导出")
        try:
            ok, detail = exporter.prepare_and_export(page_ready=page_ready)
        except Exception as exc:  # noqa: BLE001 - 单条失败不拖累其它条目
            print(f"[重建] {label} 失败: {type(exc).__name__}: {exc}")
            results.append(
                _result(label, "", "", "失败", note=f"重建失败: {type(exc).__name__}: {exc}")
            )
            continue
        if not ok:
            print(f"[重建] {label} {detail}")
            results.append(_result(label, "", "", "未生成", note=detail))
            continue
        submitted.append(task)
        submit_at[label] = dt.datetime.now()
        opened.discard(exporter.page_key)

    if not submitted:
        return results

    rows = pick_new(page, expected=len(submitted), since=since, known_ids=known_ids, interval_s=5)
    pairs, unmatched, leftover = _align_rows(rows, submitted, submit_at)
    for row in leftover:
        print(f"[重建] 多出来的行: 编号 {row.task_id} {row.name}, 未写入清单")
    for task in unmatched:
        results.append(
            _result(task.name, "", "", "未生成", note="重建后导出中心仍没有这一条, 需要人工确认")
        )

    for task in submitted:
        info = pairs.get(task.name)
        if info is None:
            continue
        name = info.name or f"export_{info.task_id}"
        filename = task.file_stem(start, end) or f"{name}_{task.name}"
        if info.status != "ready":
            results.append(
                _result(
                    task.name,
                    info.task_id,
                    name,
                    "未生成",
                    note=f"状态 {info.status}, 还没生成完, 稍后再点下载",
                )
            )
            continue
        row = _locate_row(page, info.task_id)
        if row is None:
            results.append(
                _result(task.name, info.task_id, name, "失败", note="导出中心没找到这个编号")
            )
            continue
        results.append(
            _save_download(
                page,
                row,
                task=task.name,
                task_id=info.task_id,
                name=name,
                filename=filename,
                download_dir=download_dir,
            )
        )
    return results


def download_from_manifest(
    page: Page,
    path: Path,
    download_dir: Path,
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    url: str = DOWNLOAD_CENTER_URL,
    rebuild_missing: bool = False,
    wait_s: float = 1800,
    interval_s: float = 15,
    on_progress: Callable[[str], None] | None = None,
) -> tuple[list[dict[str, str]], Path]:
    """读 tasks_*.json 补下载: 只下清单里还没拿到的, 结果合并后另存新清单。

    文件名按任务配置 + 日期范围重建(产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU),
    所以不带 --download-ids 也能得到同样的名字; 旧清单没有任务配置时退回报告名称。

    还在生成的编号不停一秒判死: 每轮重扫一次, 就绪的立刻下, 剩下的继续等,
    最多等 wait_s 秒(默认 30 分钟, US 产品表现 ASIN 30 天通常要 8~20 分钟)。
    """
    results, tasks, file_start, file_end = read_manifest(Path(path))
    start = start or file_start
    end = end or file_end
    missing_id = [item for item in results if not item.get("编号")]
    pending = [item for item in results if item.get("编号") and item.get("状态") != "已下载"]
    download_dir = Path(download_dir)
    download_dir.mkdir(parents=True, exist_ok=True)

    if not pending and not missing_id:
        print("[补下载] 清单里的任务都已下载过, 无需操作")
        return results, Path(path)
    print(f"[补下载] 清单 {path}: 待补 {len(pending)} 个, 文件名日期段 {start} ~ {end}")
    if missing_id and not rebuild_missing:
        for item in missing_id:
            print(
                f"[补下载] 跳过 {item.get('任务')}: 清单里没有编号; "
                "加 --rebuild-missing 让它自动重建后再下"
            )

    fresh: list[dict[str, str]] = []
    waiting = {item.get("编号") or "": item for item in pending}
    deadline = time.monotonic() + max(0.0, wait_s)
    started = time.monotonic()
    while waiting:
        page.goto(url, wait_until="domcontentloaded")
        wait_idle(page)
        _wait_rows(page)
        header, _, _ = _scan(page)
        for task_id, item in list(waiting.items()):
            label = item.get("任务") or ""
            name = item.get("报告名称") or ""
            task = tasks.get(label)
            filename = (task.file_stem(start, end) if task else "") or f"{name}_{label}".strip("_")
            row = _locate_row(page, task_id)
            if row is None:
                fresh.append(_result(label, task_id, name, "失败", note="导出中心没找到这个编号"))
                waiting.pop(task_id, None)
                continue
            name = name or _cell_text(row, header.get("name")) or f"export_{task_id}"
            text = _clean(row.inner_text())
            status = _classify(text)
            if status == "failed":
                fresh.append(
                    _result(label, task_id, name, "失败", note=f"领星导出失败: {text[:160]}")
                )
                waiting.pop(task_id, None)
                continue
            if status != "ready":
                continue  # 还在生成, 留在 waiting 里下一轮再看
            fresh.append(
                _save_download(
                    page,
                    row,
                    task=label,
                    task_id=task_id,
                    name=name,
                    filename=filename,
                    download_dir=download_dir,
                )
            )
            waiting.pop(task_id, None)
        if not waiting:
            break
        elapsed = int(time.monotonic() - started)
        if time.monotonic() >= deadline:
            for task_id, item in waiting.items():
                fresh.append(
                    _result(
                        item.get("任务") or "",
                        task_id,
                        item.get("报告名称") or "",
                        "未生成",
                        note=f"领星还显示处理中, 已等 {elapsed} 秒; 稍后再点下载即可, 不用重建",
                    )
                )
            break
        pause = int(min(interval_s, max(1.0, deadline - time.monotonic())))
        message = f"还有 {len(waiting)} 个在生成(已等 {elapsed}s), {pause}s 后再看: " + ", ".join(
            waiting
        )
        print(f"[补下载] {message}", flush=True)
        if on_progress is not None:
            on_progress(message)
        page.wait_for_timeout(pause * 1000)

    if missing_id and rebuild_missing:
        fresh.extend(
            rebuild_missing_tasks(
                page, missing_id, tasks, download_dir, start=start, end=end, url=url
            )
        )

    merged = _merge_results(results, fresh)
    return merged, _write_manifest(merged, tasks=list(tasks.values()), start=start, end=end)


def download_all(
    page: Page,
    rows: list[TaskRow],
    tasks: list[Task],
    download_dir: Path,
    *,
    start: dt.date | None = None,
    end: dt.date | None = None,
    url: str = DOWNLOAD_CENTER_URL,
    submitted_at: dict[str, dt.datetime] | None = None,
) -> tuple[list[dict[str, str]], Path]:
    """把本批任务逐个下载, 同时落 manifest。

    文件名统一走 `Task.file_stem`: 产品表现 ASIN 日 2026.11.03-2026.12.02 US+DE+AU / Listing US。
    配对交给 `_align_rows`: 认不齐的那组直接不下, 不会出现「内容是 A、文件名是 B」。
    """
    download_dir = Path(download_dir)
    download_dir.mkdir(parents=True, exist_ok=True)
    pairs, _unmatched, leftover = _align_rows(rows, tasks, submitted_at)
    results: list[dict[str, str]] = []

    for task in tasks:
        info = pairs.get(task.name)
        if info is None:
            results.append(
                _result(task.name, "", "", "未生成", note="导出中心没认到这一条, 未下载")
            )
            continue
        filename = task.file_stem(start, end) or f"{info.name}_{task.name}"
        if info.status != "ready":
            # 等生成超时后仍没就绪: 这条不下载, 但保留在结果里, 不至于静默消失
            results.append(
                _result(
                    task.name, info.task_id, info.name, "未生成", note=f"状态 {info.status}, 未下载"
                )
            )
            continue
        with timing.timed("下载中心跳转"):
            page.goto(url, wait_until="domcontentloaded")
            wait_idle(page)
            _wait_rows(page)
        with timing.timed(f"点下载 {task.name}"):
            row = _locate_row(page, info.task_id)
            if row is None:
                results.append(
                    _result(task.name, info.task_id, info.name, "失败", note="刷新后没找到这一行")
                )
                continue
            results.append(
                _save_download(
                    page,
                    row,
                    task=task.name,
                    task_id=info.task_id,
                    name=info.name,
                    filename=filename,
                    download_dir=download_dir,
                )
            )

    # 多认出来的行不静默丢弃: 可能是上一批或手工导出的, 让人能看见并用 --download-ids 处理
    for row in leftover:
        results.append(
            _result(
                "未识别",
                row.task_id,
                row.name,
                "失败",
                note="这一行没配上任务, 未下载; 可用 --download-ids 指定",
            )
        )

    return results, _write_manifest(results, tasks=tasks, start=start, end=end)


def download_by_ids(
    page: Page,
    pairs: list[tuple[str, str]],
    download_dir: Path,
    *,
    url: str = DOWNLOAD_CENTER_URL,
) -> tuple[list[dict[str, str]], Path]:
    """兜底: 按「(任务名, 编号)」直接下载, 不走本批识别和顺序配对。

    导出中心已经生成好、但程序没认出来时用; 报告名称从行里读, 读不到就用编号。
    """
    download_dir = Path(download_dir)
    download_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, str]] = []

    for task, task_id in pairs:
        label = task or task_id
        page.goto(url, wait_until="domcontentloaded")
        wait_idle(page)
        _wait_rows(page)
        header, _, _ = _scan(page)
        row = _locate_row(page, task_id)
        if row is None:
            results.append(_result(label, task_id, "", "失败", note="导出中心没找到这个编号"))
            continue
        name = _cell_text(row, header.get("name")) or f"export_{task_id}"
        results.append(
            _save_download(
                page,
                row,
                task=label,
                task_id=task_id,
                name=name,
                filename=name,
                download_dir=download_dir,
            )
        )

    return results, _write_manifest(results)
