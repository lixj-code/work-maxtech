"""领星导出在网站里的入口: 勾「下载什么」(可多选) → 展开成任务 → 建任务 / 下载。

分组和参数(和页面上「下载什么」逐字对应):
- 销量对比-周: 产品表现 MSKU / 月粒度 / 全站点 / CNY / 4 个 7 天窗口 / 结束日 T-2
- 销量对比-月: 产品表现 MSKU / 月粒度 / 全站点 / CNY / 4 个完整月 / 上月结束
- 运营表: 产品表现 ASIN / 日粒度 / 原币种 / 30 天 / 结束日 T-2 / 站点可多选, 一站一个任务
  + 每个站点再带一份同站点的 Listing(按对应站点选国家, Listing 不按日期筛)
- 关系表: Listing 全站 + 产品表现 MSKU 总 14 天 全站 + 销量统计 MSKU 分列显示 全站 按天 14 天
- 销量统计: 销量统计页 MSKU / 分列显示 / 按天 / CNY / 5 天 / 结束日 T-2 / 一站一个任务
  (站点选择在 ERP 页面工具栏上, 导出弹窗里没有国家)

只跑 Listing 分组已撤掉(2026-12-07); 关系表保留, 三份原料一次带齐(见上)。

多选的意义: 勾几个分组 = 一次浏览器会话里按顺序建完所有任务, 只登录一次; 同名任务自动去重。

运行方式分两段: 默认「只建任务」——建完认领编号就退出(5~10 分钟), 之后在任务卡片上
点「下载」按清单补下载(2~3 分钟)。「一次跑完」仍保留, 适合人就在电脑前等着的场景。
"""

from __future__ import annotations

import datetime as dt
import json
import os
import shutil
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from lingxing_download import browser, export_center, runner
from lingxing_download.config import (
    ALL,
    DOWNLOAD_CENTER_URL,
    PROFILE_DIR,
    TASKS,
    Task,
    country_aliases,
    ensure_profile_ready,
)

# 阶段顺序必须和 AppSpec.stages 一致; ctx.stage() 会校验, 这里再挡一次是为了给出可读报错
STAGE_ORDER = ("launch", "snapshot", "submit", "generate", "download")
SUBMIT_TIMEOUT_S = 1200  # 只建任务: 建完 + 认领编号就结束
DOWNLOAD_TIMEOUT_S = 3600  # 一次跑完: 产品表现按月导出可能远超半小时
RESULT_SUFFIXES = {".xlsx", ".xls", ".csv", ".zip"}

JOB_SALES_WEEK = "销量对比-周"
JOB_SALES_MONTH = "销量对比-月"
JOB_OPS_TABLE = "运营表"
JOB_RELATION = "关系表"
JOB_SALES_STAT = "销量统计"

JOBS = (JOB_SALES_WEEK, JOB_SALES_MONTH, JOB_OPS_TABLE, JOB_RELATION, JOB_SALES_STAT)

MODE_SUBMIT = "只建任务"
MODE_FULL = "一次跑完"
MODE_DOWNLOAD = "按清单下载"  # 只由任务卡片上的「下载」按钮触发, 不在选项里露出来
MODES = (MODE_SUBMIT, MODE_FULL)

# 浏览器怎么出现: 默认后台跑(无头, 不弹窗不抢焦点); 要在旁边看着或首次登录时选「显示窗口」
BROWSER_BACKSTAGE = "后台(不弹窗)"
BROWSER_VISIBLE = "显示窗口"
BROWSERS = (BROWSER_BACKSTAGE, BROWSER_VISIBLE)

# 运营表先只做这 5 个站点, 按单站点逐个导出(原币种各站点不同, 混在一个文件里没法对齐);
# 产品表现 ASIN 和 Listing 都按这 5 个站点, 一个站点一份
ASIN_SITES = ("US", "JP", "MX", "AE", "SA")
DEFAULT_SITES = ",".join(ASIN_SITES)

# 销量统计先做这三个站点(用户 2026-12-07 的测试口径: US / DE / AU), 要加站点改这一行
SALES_STAT_SITES = ("US", "DE", "AU")
DEFAULT_SALES_STAT_SITES = ",".join(SALES_STAT_SITES)
SALES_STAT_DAYS = 5  # 结束日 T-2, 含头尾 5 天
# 运营表顺手带的那份销量统计: 全站, 按天往前 14 天
OPS_SALES_STAT_DAYS = 14

WEEK_LABELS = ("当前 7 天", "环比 7 天", "去年同期", "去年环比")
MONTH_LABELS = ("上月", "上上月", "去年同月", "去年同月前一月")

PROFILE_BUSY_MESSAGE = (
    "领星的 Chrome profile 正被占用: 同一账号不能同时跑两个任务, 请先关掉占用窗口再试"
)


def profile_in_use(profile_dir: Path | str | None = None) -> bool:
    """判断 Chrome profile 是否正被占用。

    Windows 的 Chrome / Playwright(channel=chrome) 不生成 ``SingletonLock``,
    而是在 profile 目录里用独占句柄打开 0 字节的 ``lockfile``:
    - 文件存在但能正常打开 = 强杀后的残留, 不算占用;
    - 打开时报 PermissionError = 真的被另一个 Chrome 占用。
    其它平台沿用 Chrome 的 ``SingletonLock`` 符号链接。
    """
    profile = Path(PROFILE_DIR if profile_dir is None else profile_dir)
    if os.name == "nt":
        lockfile = profile / "lockfile"
        if not lockfile.is_file():
            return False
        try:
            with open(lockfile, "r+b"):
                return False
        except OSError:
            return True
    return (profile / "SingletonLock").exists()


def _looks_like_profile_busy(exc: BaseException) -> bool:
    """启动浏览器失败时判断是不是 profile 被占用(兜底给友好提示)。"""
    text = str(exc).lower()
    return any(
        key in text
        for key in (
            "targetclosed",
            "processsingleton",
            "already in use",
            "user data directory",
            "profile",
        )
    )


def _raise_if_profile_busy() -> None:
    if profile_in_use(PROFILE_DIR):
        raise ValueError(PROFILE_BUSY_MESSAGE)


def _open_browser_logged_in(pw: Any, **kwargs: Any) -> Any:
    """包一层 open_logged_in: 启动失败且疑似 profile 被占用时给明确报错。"""
    try:
        return browser.open_logged_in(pw, **kwargs)
    except Exception as exc:  # noqa: BLE001
        if profile_in_use(PROFILE_DIR) or _looks_like_profile_busy(exc):
            raise ValueError(PROFILE_BUSY_MESSAGE) from exc
        raise


@dataclass(frozen=True)
class PlanItem:
    """一个待建任务 = 哪个分组 + 窗口/站点标签 + 具体 Task。"""

    job: str
    label: str
    task: Task


class _Stages:
    """把 runner 的 (stage_id, detail) 回调桥成 ctx.stage(), 并记住走到哪一步。

    只建任务/按清单下载会跳过中间阶段: 用 ``goto`` 显式跳过并说明原因, 阶段条上显示「跳过」
    而不是假装跑过。
    """

    def __init__(self, ctx: Any) -> None:
        self._ctx = ctx
        self._index = 0
        self._handle: Any = None

    def enter(self, stage_id: str, detail: str | None = None) -> Any:
        expected = STAGE_ORDER[self._index] if self._index < len(STAGE_ORDER) else None
        if expected != stage_id:
            raise RuntimeError(f"阶段顺序错误: 期望 {expected}, 实际 {stage_id}")
        self._handle = self._ctx.stage(stage_id)
        self._index += 1
        if detail:
            self._handle.detail(detail)
        return self._handle

    def goto(
        self, stage_id: str, detail: str | None = None, *, reason: str = "本模式不执行"
    ) -> Any:
        """跳到指定阶段, 中间的阶段逐个标记为跳过。"""
        target = STAGE_ORDER.index(stage_id)
        if target < self._index:
            raise RuntimeError(
                f"阶段不能回退: 已经到 {STAGE_ORDER[self._index - 1]}, 又要回 {stage_id}"
            )
        while self._index < target:
            skipped = STAGE_ORDER[self._index]
            self._index += 1
            self._ctx.stage(skipped).skip(reason)
            self._handle = None
        return self.enter(stage_id, detail)

    def __call__(self, stage_id: str, detail: str | None = None) -> None:
        # runner 对同一阶段会回调多次(每个任务一次), 只有第一次换阶段, 其余只更新明细
        if self._index < len(STAGE_ORDER) and STAGE_ORDER[self._index] == stage_id:
            self.enter(stage_id, detail)
        elif self._handle is not None and detail:
            self._handle.detail(detail)

    def finish(self, detail: str | None = None) -> None:
        if self._handle is not None:
            self._handle.done(detail)
            self._handle = None

    def skip_remaining(self, reason: str) -> None:
        self.finish()
        while self._index < len(STAGE_ORDER):
            handle = self._ctx.stage(STAGE_ORDER[self._index])
            self._index += 1
            handle.skip(reason)


# ------------------------------------------------------------------ 周期窗口
def _year_back(day: dt.date) -> dt.date:
    try:
        return day.replace(year=day.year - 1)
    except ValueError:  # 2 月 29 日
        return day.replace(year=day.year - 1, day=28)


def _shift_months(first_day: dt.date, months: int) -> dt.date:
    """月首日平移: 只认当月 1 号, 传进来不是 1 号也按 1 号算。"""
    total = first_day.year * 12 + (first_day.month - 1) + months
    return dt.date(total // 12, total % 12 + 1, 1)


def _month_bounds(first_day: dt.date) -> tuple[dt.date, dt.date]:
    nxt = _shift_months(first_day, 1)
    return first_day, nxt - dt.timedelta(days=1)


def _spans(today: dt.date, days: int, count: int) -> list[tuple[dt.date, dt.date]]:
    """滚动窗口: 当前 → 前一窗口 → 去年同期 → 去年同期的前一窗口。"""
    last_end = today - dt.timedelta(days=2)  # T-2: 平台数据有两天延迟
    recent: list[tuple[dt.date, dt.date]] = []
    for index in range(count):
        end = last_end - dt.timedelta(days=days * index)
        recent.append((end - dt.timedelta(days=days - 1), end))
    if count <= 1:
        return recent
    half = count // 2
    base = recent[:half]
    return base + [(_year_back(start), _year_back(end)) for start, end in base]


def _month_spans(today: dt.date) -> list[tuple[dt.date, dt.date]]:
    """完整月窗口: 上月 → 上上月 → 去年同月 → 去年同月的前一月(上月结束, 不含当月)。"""
    last = _shift_months(today.replace(day=1), -1)
    return [_month_bounds(_shift_months(last, offset)) for offset in (0, -1, -12, -13)]


def _multi(
    job: str, task: Task, spans: list[tuple[dt.date, dt.date]], labels: tuple[str, ...]
) -> list[PlanItem]:
    """同一个任务按 N 个窗口复制几份, 各自带自己的日期和名字(名字靠日期段区分)。"""
    return [
        PlanItem(
            job=job,
            label=labels[index] if index < len(labels) else f"窗口 {index + 1}",
            task=replace(task, name=f"{task.name}_{start:%y%m%d}", start=start, end=end),
        )
        for index, (start, end) in enumerate(spans)
    ]


def _sites(value: Any) -> tuple[str, ...]:
    """站点串 -> 元组; 只允许 ASIN_SITES 里的代码, 认不出的直接报错(别静默丢掉一个站点)。"""
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        raw = str(value or "").replace("，", ",").split(",")
    picked: list[str] = []
    for item in raw:
        code = item.strip().upper()
        if not code:
            continue
        if code not in ASIN_SITES:
            raise ValueError(f"不认识的站点 {code}, 可选: {' / '.join(ASIN_SITES)}")
        if code not in picked:
            picked.append(code)
    return tuple(picked) or ASIN_SITES


def _sales_sites(value: Any) -> tuple[str, ...]:
    """销量统计站点串 -> 元组; 站点代码按国家表校验(比 ASIN_SITES 宽), 认不出直接报错。"""
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        raw = str(value or "").replace("，", ",").split(",")
    picked: list[str] = []
    for item in raw:
        code = item.strip().upper()
        if not code:
            continue
        country_aliases(code)  # 未知代码在这里抛 KeyError, 带可选清单
        if code not in picked:
            picked.append(code)
    return tuple(picked) or SALES_STAT_SITES


def _jobs(value: Any) -> tuple[str, ...]:
    """分组串 -> 元组; 顺序按 JOBS 声明排, 认不出的报错, 空则默认周销量对比。"""
    if isinstance(value, (list, tuple)):
        raw = [str(item) for item in value]
    else:
        raw = str(value or "").replace("，", ",").split(",")
    picked = {item.strip() for item in raw if item.strip()}
    unknown = picked - set(JOBS)
    if unknown:
        raise ValueError(
            f"不认识的下载内容: {' / '.join(sorted(unknown))}, 可选: {' / '.join(JOBS)}"
        )
    ordered = tuple(job for job in JOBS if job in picked)
    return ordered or (JOB_SALES_WEEK,)


def _headless(inputs: dict[str, Any]) -> bool:
    """默认后台跑; 只有明确选「显示窗口」才弹出 Chrome(不抢焦点, 不占桌面)。"""
    return str(inputs.get("browser") or BROWSER_BACKSTAGE) != BROWSER_VISIBLE


def _listing_for_site(site: str) -> PlanItem:
    """运营表要的 Listing: 国家取对应站点, 一份一个站点。

    Listing 页是「当前快照」, 导出不按日期筛, 所以任务不带日期窗口, 文件名就是 `Listing US`。
    """
    return PlanItem(
        job=JOB_OPS_TABLE,
        label=f"{site} Listing",
        task=Task(name=f"listing_{site.lower()}", page="listing", countries=(site,)),
    )


def _ops_table_items(sites: tuple[str, ...], today: dt.date) -> list[PlanItem]:
    """运营表: 每个选中站点 = 1 个 30 天窗口的产品表现 ASIN + 1 份同站点的 Listing。

    站点选择复用「ASIN 站点」那一栏; 原币种各站点不同, 所以按站点拆开导, 文件名带站点便于对账。
    """
    items: list[PlanItem] = []
    for site in sites:
        for start, end in _spans(today, 30, 1):
            items.append(
                PlanItem(
                    job=JOB_OPS_TABLE,
                    label=f"{site} ASIN",
                    task=replace(
                        TASKS["product_performance_asin_day"],
                        name=f"asin_{site.lower()}_{start:%y%m%d}",
                        countries=(site,),
                        start=start,
                        end=end,
                    ),
                )
            )
        items.append(_listing_for_site(site))
    return items


def _all_sites_sales_stat_item(today: dt.date) -> PlanItem:
    """关系表要的全站销量统计: 一个文件含全部站点, 按天往前 14 天(结束日 T-2)。"""
    start, end = _spans(today, OPS_SALES_STAT_DAYS, 1)[0]
    return PlanItem(
        job=JOB_RELATION,
        label="销量统计",
        task=replace(
            TASKS["sales_stat_msku"],
            name=f"relation_sales_stat_all_{start:%y%m%d}",
            countries=ALL,
            start=start,
            end=end,
        ),
    )


def _relation_items(today: dt.date) -> list[PlanItem]:
    """关系表的三份原料: Listing 全站 + 产品表现 MSKU 总 14 天 全站
    + 销量统计 MSKU 分列 14 天 全站。

    关系表应用按文件名认「产品表现MSKU*」并按 (店铺, 站点, MSKU) 汇总, 只要 MSKU 维度;
    用「总」粒度 + 与销量统计同一个 14 天窗口, 两份数据日期对得上。
    """
    items = [PlanItem(job=JOB_RELATION, label="Listing", task=TASKS["listing_all"])]
    start, end = _spans(today, OPS_SALES_STAT_DAYS, 1)[0]
    items.append(
        PlanItem(
            job=JOB_RELATION,
            label="产品表现 MSKU",
            task=replace(
                TASKS["product_performance_msku_all"],
                name=f"relation_perf_msku_all_{start:%y%m%d}",
                countries=ALL,
                start=start,
                end=end,
            ),
        )
    )
    items.append(_all_sites_sales_stat_item(today))
    return items


def _sales_stat_items(sites: tuple[str, ...], today: dt.date) -> list[PlanItem]:
    """销量统计: 一个站点一个任务(站点只能在 ERP 页面上选, 一份文件只含一个站点)。"""
    items: list[PlanItem] = []
    for site in sites:
        for start, end in _spans(today, SALES_STAT_DAYS, 1):
            items.append(
                PlanItem(
                    job=JOB_SALES_STAT,
                    label=site,
                    task=replace(
                        TASKS["sales_stat_msku"],
                        name=f"sales_stat_msku_{site.lower()}_{start:%y%m%d}",
                        countries=(site,),
                        start=start,
                        end=end,
                    ),
                )
            )
    return items


def _plan(
    job: str,
    sites: tuple[str, ...],
    today: dt.date,
    sales_sites: tuple[str, ...] = SALES_STAT_SITES,
) -> list[PlanItem]:
    """选中的单个分组 → 具体任务清单。"""
    if job == JOB_SALES_WEEK:
        # 周窗口也走「月」粒度导出: 领星按整段返回一个值, 一份文件 = 一个周期
        return _multi(
            job, TASKS["product_performance_msku_month"], _spans(today, 7, 4), WEEK_LABELS
        )
    if job == JOB_SALES_MONTH:
        return _multi(
            job, TASKS["product_performance_msku_month"], _month_spans(today), MONTH_LABELS
        )
    if job == JOB_OPS_TABLE:
        return _ops_table_items(sites, today)
    if job == JOB_RELATION:
        return _relation_items(today)
    if job == JOB_SALES_STAT:
        return _sales_stat_items(sales_sites, today)
    raise ValueError(f"不认识的下载内容: {job!r}")


def _plan_all(
    jobs: tuple[str, ...],
    sites: tuple[str, ...],
    today: dt.date,
    sales_sites: tuple[str, ...] = SALES_STAT_SITES,
) -> list[PlanItem]:
    """多个分组合起来排; 同名任务只留一次(关系表和只跑 Listing 都会要 Listing)。"""
    items: list[PlanItem] = []
    seen: set[str] = set()
    for job in jobs:
        for item in _plan(job, sites, today, sales_sites):
            if item.task.name in seen:
                continue
            seen.add(item.task.name)
            items.append(item)
    return items


# ------------------------------------------------------------------ 产物
def _result_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path
        for path in directory.iterdir()
        if path.is_file()
        and path.suffix.lower() in RESULT_SUFFIXES
        and ".partial" not in path.name
        and not path.name.startswith("~$")
    )


def _register_outputs(ctx: Any, before: set[Path]) -> int:
    """只登记本次新落盘的文件, 复用输出目录时不把上一轮的产物重复登记一遍。"""
    files = [path for path in _result_files(ctx.output_dir) if path not in before]
    for path in files:
        ctx.add_artifact(path, description="领星导出的报告")
    return len(files)


def _keep_manifest(ctx: Any, manifest: Path) -> None:
    """清单在 LOG_DIR 里, 前端产物区只认输出目录, 所以复制一份进输出目录。"""
    source = Path(manifest)
    if not source.is_file():
        return
    target = ctx.output_dir / source.name
    if source.resolve() != target.resolve():
        shutil.copy2(source, target)
    ctx.add_artifact(target, kind="dump", description="任务清单(下载按钮按它补下载)")


def manifest_pending_counts(path: Path) -> tuple[int, int] | None:
    """读清单里还有几条没下完 -> (可补下载条数, 总数); 读不到返回 None。

    还在「未生成」里的条目也算可补: download_from_manifest 会等它生成(最多 30 分钟);
    只有全部「已下载」才不需要再点「下载」。读 manifest 只读本地 JSON, 不碰网络。
    """
    try:
        results, _tasks, _start, _end = export_center.read_manifest(path)
    except Exception:  # noqa: BLE001 - 坏文件不阻塞界面按钮判定
        return None
    if not results:
        return None
    left = sum(1 for item in results if item.get("状态") != "已下载")
    return left, len(results)


def _log_items(ctx: Any, items: list[PlanItem]) -> None:
    ctx.log(f"展开成 {len(items)} 个导出任务:")
    for item in items:
        ctx.log(f"  - [{item.job} / {item.label}] {item.task.file_stem()}.xlsx")


def _submitted_rows(manifest: Path) -> list[dict[str, Any]]:
    results, _, _, _ = export_center.read_manifest(manifest)
    return [
        {
            "任务": item.get("任务", ""),
            "编号": item.get("编号", ""),
            "状态": item.get("状态", ""),
            "说明": item.get("说明", ""),
        }
        for item in results
    ]


# ------------------------------------------------------------------ 两条运行路径
def _run_batch(
    ctx: Any,
    jobs: tuple[str, ...],
    sites: tuple[str, ...],
    sales_sites: tuple[str, ...],
    mode: str,
) -> None:
    items = _plan_all(jobs, sites, dt.date.today(), sales_sites)
    ctx.log(f"下载内容: {' + '.join(jobs)} / {mode} → {len(items)} 个导出任务")
    _log_items(ctx, items)
    tasks = [item.task for item in items]

    before = set(_result_files(ctx.output_dir))
    submit_only = mode == MODE_SUBMIT
    captured: dict[str, Path] = {}
    stages = _Stages(ctx)
    headless = _headless(ctx.inputs)
    ctx.log("浏览器: 后台运行(不弹窗)" if headless else "浏览器: 显示窗口")
    code = runner.run(
        tasks_override=tasks,
        download_dir=ctx.output_dir,
        headless=headless,
        timeout_s=SUBMIT_TIMEOUT_S if submit_only else DOWNLOAD_TIMEOUT_S,
        submit_only=submit_only,
        on_stage=stages,
        on_manifest=lambda path: captured.setdefault("manifest", path),
    )

    if submit_only:
        stages.finish("任务编号已拿到")
        stages.skip_remaining("只建任务: 等生成好后点任务卡片上的「下载」")
    else:
        stages.finish("下载结束")
        stages.skip_remaining("本批没有走到这一步")

    manifest = captured.get("manifest")
    if manifest is not None:
        _keep_manifest(ctx, manifest)

    if submit_only:
        if manifest is None:
            raise ValueError("没有拿到任务清单, 建任务可能全部失败, 具体原因见上方日志")
        rows = _submitted_rows(manifest)
        got = sum(1 for row in rows if row["编号"])
        ctx.set_summary(
            分组=len(jobs), 导出任务=len(items), 已提交=got, 未认到编号=len(rows) - got, 模式=mode
        )
        if rows:
            ctx.add_summary_group("任务编号", rows)
        ctx.log(f"已提交 {got}/{len(rows)} 个任务; 生成好后在任务卡片点「下载」")
        if code != 0 or got == 0:
            ctx.warn("本批有任务没建成功或没认到编号, 详见日志")
        return

    files = _register_outputs(ctx, before)
    if files == 0:
        raise ValueError("领星导出没有产出任何文件, 具体原因见上方日志")
    ctx.set_summary(分组=len(jobs), 导出任务=len(items), 下载文件=files, 模式=mode)
    if code != 0:
        ctx.warn(f"本批有失败或未生成的任务, 成功落盘 {files} 个文件")


def _run_download(ctx: Any, manifest_path: Path) -> None:
    """按清单补下载: 只开浏览器 → 登录 → 导出中心按编号点下载, 不重新建任务。"""
    results, _tasks, _start, _end = export_center.read_manifest(manifest_path)
    pending = [item for item in results if item.get("编号") and item.get("状态") != "已下载"]
    missing = [item for item in results if not item.get("编号")]
    ctx.log(
        f"清单 {manifest_path.name}: 共 {len(results)} 条, 待下载 {len(pending)} 条"
        + (f", 没编号要重建 {len(missing)} 条" if missing else "")
    )
    root_name = _manifest_root_name(manifest_path)
    if not pending and not missing:
        # 已经全部下载过: 不算失败, 直接完成; 清单本身已是最终状态, 无需打开浏览器
        ctx.set_summary(清单=manifest_path.name, 已下载=len(results), 失败=0, 落盘文件=0)
        _keep_manifest(ctx, manifest_path)
        ctx.log("这份清单里的任务都已经下载过, 无需重复下载")
        stages = _Stages(ctx)
        stages.skip_remaining("清单内任务均已下载, 无需打开浏览器")
        return

    before = set(_result_files(ctx.output_dir))
    stages = _Stages(ctx)
    stages.goto("launch", "启动 Chrome")
    ensure_profile_ready(PROFILE_DIR)
    _raise_if_profile_busy()

    fresh: list[dict[str, str]] = []
    new_manifest = manifest_path
    with sync_playwright() as pw:
        browser_ctx, page, _target = _open_browser_logged_in(
            pw,
            url=DOWNLOAD_CENTER_URL,
            profile_dir=PROFILE_DIR,
            download_dir=ctx.output_dir,
            headless=_headless(ctx.inputs),
            slow_mo=0,
            notify=ctx.log,
        )
        try:
            handle = stages.goto(
                "download", f"下载 {len(pending)} 个文件", reason="按清单下载不需要重新建任务"
            )
            fresh, new_manifest = export_center.download_from_manifest(
                page,
                manifest_path,
                ctx.output_dir,
                rebuild_missing=True,
                on_progress=handle.detail,
            )
            handle.detail(f"已下载 {sum(1 for item in fresh if item.get('状态') == '已下载')} 个")
        finally:
            try:
                browser_ctx.close()
            except Exception:  # noqa: BLE001 - 浏览器被手动关掉时 close 会抛 TargetClosedError
                pass
    stages.finish("下载结束")
    stages.skip_remaining("本批没有走到这一步")

    new_files = [p for p in _result_files(ctx.output_dir) if p not in before]
    merged_results = _read_results(new_manifest) or []
    if not new_files:
        waiting = [item for item in fresh if item.get("状态") == "未生成"]
        if waiting and len(waiting) == len(fresh):
            # 任务都在, 只是还没生成完: 这不是失败, 过几分钟再点一次「下载」即可
            # 没下到文件不写回清单, 原卡片按钮仍在, 可稍后重试
            ctx.warn(f"{len(waiting)} 个任务还没生成完, 过几分钟再点一次「下载」即可")
            return
        raise ValueError("没有下载到任何文件, 具体原因见上方日志")

    # 下载成功(至少落盘一个文件)才把合并后的最新状态写回本批清单链:
    # 新清单(LOG_DIR) + 本次输入清单 + 根清单(按清单文件名绑定, 不按任务名集合猜同批)
    if merged_results:
        _sync_manifest_chain(new_manifest, manifest_path, ctx.output_dir, merged_results, root_name)
    _keep_manifest(ctx, new_manifest)
    _register_outputs(ctx, before)
    done = [item for item in fresh if item.get("状态") == "已下载"]
    bad = [item for item in fresh if item.get("状态") not in ("已下载", "未生成")]
    remaining = sum(1 for item in (merged_results or fresh) if item.get("状态") != "已下载")
    ctx.set_summary(
        清单=manifest_path.name,
        已下载=len(done),
        失败=len(bad),
        落盘文件=len(new_files),
        未下完=remaining,
    )
    if fresh:
        ctx.add_summary_group(
            "结果",
            [
                {
                    "任务": item.get("任务", ""),
                    "编号": item.get("编号", ""),
                    "状态": item.get("状态", ""),
                    "文件": Path(item.get("文件", "")).name if item.get("文件") else "",
                }
                for item in fresh
            ],
        )
    if remaining:
        ctx.warn(f"还有 {remaining} 个任务未下完, 可过几分钟再点「下载」继续补下")


def _read_results(path: Path) -> list[dict[str, Any]] | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("结果"), list):
            return data["结果"]
        if isinstance(data, list):
            return data
    except Exception:  # noqa: BLE001
        pass
    return None


def _manifest_root_name(path: Path) -> str:
    """清单链的根清单文件名(优先读清单里的「根清单」, 旧清单退回自身文件名)。"""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            root = str(raw.get("根清单") or "").strip()
            if root:
                return Path(root).name
    except Exception:  # noqa: BLE001
        pass
    return Path(path).name


def _write_results(path: Path, results: list[dict[str, Any]], root_name: str = "") -> None:
    """原子写回清单状态(保留任务配置与日期段, 记录根清单名); 读不了就不写, 不阻断流程。"""
    target = Path(path)
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(raw, dict):
        raw["结果"] = results
        if root_name:
            raw["根清单"] = root_name
        payload: Any = raw
    elif isinstance(raw, list):
        payload = results
    else:
        return
    tmp = target.with_name(target.name + ".partial")
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        try:
            tmp.unlink()
        except OSError:
            pass


def _sync_manifest_chain(
    new_manifest: Path,
    manifest_path: Path,
    output_dir: Path,
    results: list[dict[str, Any]],
    root_name: str,
) -> None:
    """把合并后的最新状态写回本批清单链(按文件名绑定, 不扫目录猜同批)。

    只更新三处: LOG_DIR 新清单、本次输入的清单、根清单(在输出目录里的同名副本)。
    同目录里其它批次的 tasks_*.json(哪怕任务名一样)不会被覆盖。
    """
    _write_results(new_manifest, results, root_name)
    _write_results(manifest_path, results, root_name)
    root_path = Path(output_dir) / root_name if root_name else None
    if root_path is not None and root_path.is_file():
        try:
            if root_path.resolve() != Path(manifest_path).resolve():
                _write_results(root_path, results, root_name)
        except OSError:
            pass


def run(ctx: Any) -> None:
    ensure_profile_ready(PROFILE_DIR)
    _raise_if_profile_busy()
    mode = str(ctx.inputs.get("mode") or MODE_SUBMIT)
    if mode == MODE_DOWNLOAD:
        manifest = str(ctx.inputs.get("manifest") or "").strip()
        if not manifest:
            raise ValueError("按清单下载缺少任务清单")
        _run_download(ctx, Path(manifest))
        return
    jobs = _jobs(ctx.inputs.get("jobs") or ctx.inputs.get("job") or JOBS[0])
    try:
        _run_batch(
            ctx,
            jobs,
            _sites(ctx.inputs.get("sites")),
            _sales_sites(ctx.inputs.get("sales_sites")),
            mode,
        )
    except ValueError:
        raise
    except Exception as exc:  # noqa: BLE001 - 浏览器启动被 profile 占用挡住时给可读提示
        if profile_in_use(PROFILE_DIR) or _looks_like_profile_busy(exc):
            raise ValueError(PROFILE_BUSY_MESSAGE) from exc
        raise


# ------------------------------------------------------------------ 预览 / 预检
def _kind(task: Task) -> str:
    """文件卡片上的一行小字: 什么维度、什么粒度、什么币种。"""
    if task.page == "listing":
        return "Listing"
    parts = [task.dim or "", task.granularity or "", task.currency or ""]
    return " · ".join(part for part in parts if part)


def _window(task: Task) -> str:
    if not task.start or not task.end:
        return ""
    return f"{task.start:%Y.%m.%d}-{task.end:%Y.%m.%d}"


def _sites_text(task: Task) -> str:
    return "+".join(task.countries) if isinstance(task.countries, tuple) else "全站"


def plan_preview(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """页面上「这个分组会下哪些文件」: 只算名字, 不碰网络。

    所有分组都算一遍(每个最多 5 条, 纯字符串拼装): 未勾选的分组也能显示文件数。
    """
    jobs = _jobs(inputs.get("jobs") or inputs.get("job"))
    sites = _sites(inputs.get("sites"))
    sales_sites = _sales_sites(inputs.get("sales_sites"))
    today = dt.date.today()
    groups = []
    for job in JOBS:
        files = [
            {
                "label": item.label,
                "file": f"{item.task.file_stem()}.xlsx",
                "kind": _kind(item.task),
                "window": _window(item.task),
                "sites": _sites_text(item.task),
            }
            for item in _plan(job, sites, today, sales_sites)
        ]
        groups.append({"id": job, "count": len(files), "files": files})
    total = len(_plan_all(jobs, sites, today, sales_sites))
    return {
        "groups": groups,
        "total": total,
        "jobs": list(jobs),
        "sites": list(sites),
        "sales_sites": list(sales_sites),
    }


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """起任务前挡掉能挡的错: 选项是否认识、清单在不在、profile 是否被 Chrome 占用。"""
    from maxtech_backend.utils.preflight import report, slot_check

    checks: list[dict[str, Any]] = []
    warnings: list[str] = []

    mode = str(inputs.get("mode") or MODE_SUBMIT)
    if mode == MODE_DOWNLOAD:
        manifest = Path(str(inputs.get("manifest") or ""))
        ok = manifest.is_file()
        checks.append(
            slot_check(
                "manifest",
                ok=ok,
                message=f"按清单下载 · {manifest.name}" if ok else "任务清单不存在, 无法下载",
            )
        )
        checks.append(
            slot_check(
                "jobs", ok=True, level="warn", message="不会重新建任务, 只把清单里的编号下下来"
            )
        )
    else:
        try:
            jobs = _jobs(inputs.get("jobs") or inputs.get("job"))
            sites = _sites(inputs.get("sites"))
            sales_sites = _sales_sites(inputs.get("sales_sites"))
            items = _plan_all(jobs, sites, dt.date.today(), sales_sites)
        except ValueError as exc:
            checks.append(slot_check("jobs", ok=False, message=str(exc)))
        except KeyError as exc:
            checks.append(slot_check("sales_sites", ok=False, message=f"站点不认识: {exc}"))
        else:
            per_job = " + ".join(
                f"{job} {sum(1 for item in items if item.job == job)}" for job in jobs
            )
            site_text = f" · 运营表站点 {'/'.join(sites)}" if JOB_OPS_TABLE in jobs else ""
            if JOB_SALES_STAT in jobs:
                site_text += f" · 销量统计站点 {'/'.join(sales_sites)}"
            checks.append(
                slot_check(
                    "jobs",
                    ok=True,
                    message=f"{per_job} → 共 {len(items)} 个文件{site_text}",
                )
            )

    ensure_profile_ready(PROFILE_DIR)
    if profile_in_use(PROFILE_DIR):
        warnings.append("领星的 Chrome profile 正被占用: 先关掉自动打开的那个 Chrome 窗口再开始")
        checks.append(
            slot_check(
                "mode",
                ok=False,
                level="error",
                message="profile 已被 Chrome 占用: 同一账号不能同时跑两个任务, 请先关掉占用窗口",
            )
        )
    else:
        checks.append(slot_check("mode", ok=True, message="浏览器 profile 空闲"))

    return report(
        ok=not any(check["level"] == "error" for check in checks),
        checks=checks,
        sources=[],
        warnings=warnings,
    )
