"""两阶段编排: 先在各个页面把导出任务都建好, 再去导出中心统一等待并下载。

阶段一: 逐任务 打开页面 -> 重置/筛选 -> 查筛选结果条数 -> 点导出(0 条直接跳过)
阶段二: 导出中心轮询本批任务, 全部生成成功后逐个下载

单站点出错不中断整批: 失败的记到 build_failed, 0 条的记到 skipped, 最后一起汇总。
"""

from __future__ import annotations

import datetime as dt
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

from lingxing_download import browser, export_center, timing
from lingxing_download.config import (
    ALL,
    LOG_DIR,
    PROFILE_DIR,
    TASKS,
    Task,
    country_aliases,
    default_date_range,
)
from lingxing_download.pages import build_exporter
from lingxing_download.ui import ExportRejected

# 站点代码别名: 用户习惯写 UK, 领星面板/内部代码是 GB
SITE_ALIASES = {"UK": "GB"}

_LOG_FILE: Path | None = None


def log(message: str) -> None:
    global _LOG_FILE
    stamp = dt.datetime.now()
    line = f"[{stamp:%H:%M:%S}] {message}"
    print(line, flush=True)
    if _LOG_FILE is None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        _LOG_FILE = LOG_DIR / f"batch_{stamp:%Y%m%d_%H%M%S}.log"
    with _LOG_FILE.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def resolve_tasks(names: list[str], perf_countries: str = ALL) -> list[Task]:
    """任务名列表 -> Task 列表; perf_countries 覆盖产品表现任务的国家。"""
    if not names or "all" in (name.lower() for name in names):
        names = list(TASKS)

    unknown = [name for name in names if name not in TASKS]
    if unknown:
        raise SystemExit(f"未知任务: {', '.join(unknown)}; 可选: {', '.join(TASKS)}, all")

    countries: tuple[str, ...] | str = (
        ALL
        if perf_countries == ALL
        else tuple(code.strip().upper() for code in perf_countries.split(",") if code.strip())
    )

    tasks: list[Task] = []
    for name in names:
        task = TASKS[name]
        if task.page == "performance" and countries != ALL:
            task = replace(task, countries=countries)
        tasks.append(task)
    return tasks


def resolve_sites(sites: str) -> list[Task]:
    """站点代码串 -> 每个站点一个 listing 任务(按给定顺序), 用于逐站点验收。

    页面文案与内部代码不一致的走 SITE_ALIASES(UK -> GB); 配置里没有的代码直接报错。
    """
    tasks: list[Task] = []
    seen: set[str] = set()
    for raw in sites.split(","):
        code = raw.strip().upper()
        if not code:
            continue
        key = SITE_ALIASES.get(code, code)
        if key in seen:
            continue
        seen.add(key)
        country_aliases(key)  # 未知代码在这里抛 KeyError, 带可选清单
        tasks.append(Task(name=f"listing_{code.lower()}", page="listing", countries=(key,)))
    if not tasks:
        raise SystemExit("--sites 里没有有效站点代码")
    return tasks


def resolve_sales_stat_sites(sites: str) -> list[Task]:
    """站点代码串 -> 每个站点一个销量统计任务(一个站点一个文件)。

    销量统计的站点只能在页面上选, 所以要按站点拆任务; 页面文案与内部代码不一致的
    走 SITE_ALIASES(UK -> GB), 配置里没有的代码直接报错。
    """
    tasks: list[Task] = []
    seen: set[str] = set()
    for raw in sites.split(","):
        code = raw.strip().upper()
        if not code:
            continue
        key = SITE_ALIASES.get(code, code)
        if key in seen:
            continue
        seen.add(key)
        country_aliases(key)  # 未知代码在这里抛 KeyError, 带可选清单
        tasks.append(
            replace(
                TASKS["sales_stat_msku"],
                name=f"sales_stat_msku_{key.lower()}",
                countries=(key,),
            )
        )
    if not tasks:
        raise SystemExit("--sales-sites 里没有有效站点代码")
    return tasks


def _report_submitted(
    results: list[dict[str, str]],
    skipped: list[dict[str, str]],
    build_failed: list[dict[str, str]],
    manifest: Path | None,
    batch_start: float,
) -> int:
    """--submit-only 收尾: 打印可复制的「任务名=编号」清单, 以及之后补下载的命令。"""
    got = [(item["任务"], item["编号"]) for item in results if item["编号"]]
    print("\n===== 已提交 =====")
    for task, task_id in got:
        print(f"{task}={task_id}")
    for item in skipped:
        print(f"[SKIP] {item['任务']} {item['说明']}")
    for item in build_failed:
        print(f"[FAIL] {item['任务']} {item['说明']}")
    if manifest is not None:
        print(f"\n任务清单: {manifest}")
        print(f"补下载(只下还没拿到的): python -m lingxing_download --from-manifest {manifest}")
    log(
        f"已提交 {len(got)}/{len(results)} 个任务, 没认到编号 {len(results) - len(got)} 个, "
        f"0 条跳过 {len(skipped)} 个, 建任务失败 {len(build_failed)} 个"
        + (f"; 任务清单: {manifest}" if manifest else "")
    )
    log(f"总耗时 {timing.elapsed(batch_start)}")
    print(timing.summary())
    return 0 if len(got) == len(results) and not build_failed else 1


_PAGE_ORDER = {"performance": 0, "listing": 1, "sales_stat": 2}


def _has_id(results: list[dict[str, str]], name: str) -> bool:
    return any(item["任务"] == name and item.get("编号") for item in results)


def _submit_task(
    page: Page, task: Task, start: dt.date, end: dt.date, *, manual: bool = False
) -> tuple[bool, str]:
    """建一个任务的导出; 首次提交和批内重建共用, 保证两边行为一致。"""
    exporter = build_exporter(page, task, start=task.start or start, end=task.end or end)
    return exporter.prepare_and_export(manual=manual, page_ready=False)


def run(
    *,
    task_names: list[str] | None = None,
    tasks_override: list[Task] | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
    perf_countries: str = ALL,
    sites: str | None = None,
    sales_sites: str | None = None,
    download_dir: Path | None = None,
    profile_dir: Path | None = None,
    headless: bool = False,
    manual: bool = False,
    slow_mo: int = 0,
    timeout_s: int = 1800,
    interval_s: int = 20,
    submit_only: bool = False,
    on_stage: Callable[[str, str | None], None] | None = None,
    on_manifest: Callable[[Path], None] | None = None,
) -> int:
    """跑一批导出任务。

    ``on_stage(stage_id, detail)`` / ``on_manifest(path)`` 是给网页用的观测点,
    默认 None 时行为和命令行完全一致(不回调、不影响流程)。
    """

    def _stage(stage_id: str, detail: str | None = None) -> None:
        if on_stage is not None:
            on_stage(stage_id, detail)

    tasks = tasks_override or (
        resolve_sales_stat_sites(sales_sites)
        if sales_sites
        else resolve_sites(sites)
        if sites
        else resolve_tasks(task_names or [], perf_countries)
    )
    # 同一页面的任务排在一起建: Listing 页建完一个站点直接建下一个, 不用每个站点重开页面。
    # 运营表原本是「站点 ASIN → 站点 Listing」交替, Listing 页面每次都被别的页面顶掉,
    # 5 个站点白白多加载 4 次(约 32 秒)。排序是稳定的, 同类任务之间先后不变。
    tasks = sorted(tasks, key=lambda task: _PAGE_ORDER.get(task.page, 9))
    default_start, default_end = default_date_range()
    start = start or default_start
    end = end or default_end

    timing.set_logger(log)  # 计时行也写进 logs/batch_*.log
    batch_start = time.perf_counter()

    log(f"任务({len(tasks)}): {', '.join(task.name for task in tasks)}")
    if any(task.start for task in tasks):
        log("日期范围: 各任务使用自己的窗口")
    elif any(task.use_date_range for task in tasks):
        log(f"日期范围: {start} ~ {end} (含头尾 {(end - start).days + 1} 天)")

    skipped: list[dict[str, str]] = []
    build_failed: list[dict[str, str]] = []
    results: list[dict[str, str]] = []
    manifest: Path | None = None

    with sync_playwright() as pw:
        _stage("launch", "启动 Chrome")
        # 无头模式撞上登录页会自动换可见窗口; 其余时候不弹窗、不抢焦点
        ctx, page, target = browser.open_logged_in(
            pw,
            tasks[0].url,
            profile_dir=profile_dir or PROFILE_DIR,
            download_dir=download_dir,
            headless=headless,
            slow_mo=slow_mo,
            notify=log,
        )
        log(f"下载目录: {target}")
        try:
            # 建任务前先记下导出中心已有的编号: 之后新出现的编号就是本批, 不依赖时间/时区
            _stage("snapshot", "记录导出中心已有编号")
            with timing.timed("导出中心快照"):
                known_ids = export_center.snapshot_ids(page)
            since = dt.datetime.now() - dt.timedelta(seconds=60)
            submitted: list[Task] = []
            submitted_at: dict[str, dt.datetime] = {}
            opened: set[str] = set()
            for index, task in enumerate(tasks, start=1):
                _stage("submit", f"{index}/{len(tasks)} {task.name}")
                exporter = build_exporter(
                    page, task, start=task.start or start, end=task.end or end
                )
                # 同一页面上的多个任务共用一次页面加载; 但上一个任务一旦提交过导出,
                # 页面状态就不可靠了(opened 里已被摘掉), 下一个任务会重新加载。
                # 只有一个标签页: 中途打开别的页面, 之前打开的就不在了。
                # 2026-12-11 listing_mx 就因为中间建了 ASIN 任务, 还按「已打开」去复用,
                # 在产品表现页上找「子体」白等 15 秒。
                page_ready = exporter.page_key in opened
                if not page_ready:
                    opened.clear()
                opened.add(exporter.page_key)
                if page_ready:
                    log(f"[建任务] {task.name} 复用已打开的页面")
                else:
                    log(f"[建任务] {task.name} 打开 {task.url}")
                try:
                    with timing.timed(f"建任务 {task.name}"):
                        ok_submit, detail = exporter.prepare_and_export(
                            manual=manual, page_ready=page_ready
                        )
                except ExportRejected as exc:
                    # 领星明确拒绝(如数据超过 100 万行): 同样的筛选重来还是被拒, 不重试
                    opened.discard(exporter.page_key)
                    log(f"[建任务] {task.name} 被领星拒绝: {exc}")
                    build_failed.append(
                        {"任务": task.name, "说明": f"领星拒绝导出: {exc}"}
                    )
                    continue
                except Exception as exc:
                    # 页面可能没开成, 下个同页面任务重新加载; 单个站点出错不中断整批
                    opened.discard(exporter.page_key)
                    log(
                        f"[建任务] {task.name} 失败: {type(exc).__name__}: {exc}; "
                        "重新加载页面后重试一次"
                    )
                    try:
                        exporter = build_exporter(
                            page,
                            task,
                            start=task.start or start,
                            end=task.end or end,
                        )
                        with timing.timed(f"建任务 {task.name}(重试)"):
                            ok_submit, detail = exporter.prepare_and_export(
                                manual=manual, page_ready=False
                            )
                    except Exception as retry_exc:  # noqa: BLE001 - 重试也失败就如实记下
                        opened.discard(exporter.page_key)
                        log(
                            f"[建任务] {task.name} 重试仍失败: "
                            f"{type(retry_exc).__name__}: {retry_exc}"
                        )
                        build_failed.append(
                            {
                                "任务": task.name,
                                "说明": f"{type(retry_exc).__name__}: {retry_exc}",
                            }
                        )
                        continue
                if ok_submit:
                    submitted.append(task)
                    submitted_at[task.name] = dt.datetime.now()
                    # 弹窗已在页面层关掉, Listing 页面可以接着建下一个站点:
                    # 每省一次整页加载约 8 秒(5 个站点就是 40 秒)。万一导出入口真坏了,
                    # 单条失败会重载重试, 不连累整批。
                    if task.page == "listing":
                        # 重试成功后页面还能用: 不记回去的话, 下个站点会白重载一次(约 9 秒)
                        opened.add(exporter.page_key)
                    else:
                        opened.discard(exporter.page_key)
                    log(f"[建任务] {task.name} 完成: {detail}")
                else:
                    log(f"[建任务] {task.name} {detail}")
                    skipped.append({"任务": task.name, "说明": detail})

            if not submitted:
                log(f"没有需要导出的任务(跳过 {len(skipped)}, 失败 {len(build_failed)}), 结束")
            elif submit_only:
                log(f"本批 {len(submitted)} 个任务已提交, 认领编号后退出(不下载)...")
                with timing.timed("认领任务编号"):
                    rows = export_center.pick_new(
                        page,
                        expected=len(submitted),
                        since=since,
                        known_ids=known_ids,
                        interval_s=min(interval_s, 5),  # 只是等编号渲染, 不用按轮询间隔等
                    )
                results, manifest = export_center.record_submitted(
                    submitted, rows, start=start, end=end, submitted_at=submitted_at
                )
                if build_failed:
                    # 建任务失败的那条也得进清单: 清单里没有它, 补下载就不知道该重建谁
                    results = results + [
                        {
                            "任务": item["任务"],
                            "编号": "",
                            "报告名称": "",
                            "状态": "未生成",
                            "文件": "",
                            "说明": item["说明"],
                        }
                        for item in build_failed
                    ]
                    manifest = export_center.write_manifest(
                        results, tasks=tasks, start=start, end=end
                    )
                # 认领不齐当场重建成, 不把「少一条」留到下次点下载才处理
                missing_tasks = [
                    task for task in submitted if not _has_id(results, task.name)
                ]
                if missing_tasks and not manual:
                    log(
                        f"[重建] {len(missing_tasks)} 条没进导出中心, 本批内重建: "
                        + ", ".join(task.name for task in missing_tasks)
                    )
                    retry_known = export_center.snapshot_ids(page)
                    retry_since = dt.datetime.now() - dt.timedelta(seconds=60)
                    retry_at: dict[str, dt.datetime] = {}
                    retry_done: list[Task] = []
                    for task in missing_tasks:
                        try:
                            ok, detail = _submit_task(page, task, start, end)
                        except Exception as exc:  # noqa: BLE001 - 单条失败不拖累其它
                            log(f"[重建] {task.name} 失败: {type(exc).__name__}: {exc}")
                            continue
                        if ok:
                            retry_done.append(task)
                            retry_at[task.name] = dt.datetime.now()
                        else:
                            log(f"[重建] {task.name} {detail}")
                    if retry_done:
                        pairs = export_center.claim_rows(
                            page,
                            retry_done,
                            submitted_at=retry_at,
                            known_ids=retry_known,
                            since=retry_since,
                        )
                        for task in retry_done:
                            row = pairs.get(task.name)
                            if row is None:
                                continue
                            for item in results:
                                if item["任务"] == task.name:
                                    item.update(
                                        {
                                            "编号": row.task_id,
                                            "报告名称": row.name,
                                            "状态": "已提交",
                                            "说明": "等待生成",
                                        }
                                    )
                        manifest = export_center.write_manifest(
                            results, tasks=tasks, start=start, end=end
                        )

                # 编号直接写进日志: 之后补下载、对账都靠它, 别让人再去翻清单文件
                for item in results:
                    if item.get("编号"):
                        log(f"[编号] {item['任务']} = {item['编号']}")
                if on_manifest is not None:
                    on_manifest(manifest)
                log(
                    f"认到编号 {sum(1 for item in results if item['编号'])}/{len(results)} 个, "
                    f"任务清单: {manifest}"
                )
                missed = [item["任务"] for item in results if not item["编号"]]
                if missed:
                    log(
                        f"[缺号] 导出中心没有这 {len(missed)} 条的行(导出没落库): "
                        f"{', '.join(missed)}; 点「下载」会按清单重建这几条"
                    )
            else:
                log(f"本批 {len(submitted)} 个任务已全部提交, 去导出中心等待生成...")
                _stage("generate", f"等 {len(submitted)} 个任务生成")
                with timing.timed("等导出生成"):
                    rows = export_center.wait_ready(
                        page,
                        expected=len(submitted),
                        since=since,
                        known_ids=known_ids,
                        timeout_s=timeout_s,
                        interval_s=interval_s,
                    )
                log("全部生成成功, 任务编号: "
                    + ", ".join(f"{row.task_id}({row.name})" for row in rows))
                _stage("download", f"下载 {len(rows)} 个文件")
                with timing.timed("下载"):
                    results, manifest = export_center.download_all(
                        page,
                        rows,
                        submitted,
                        target,
                        start=start,
                        end=end,
                        submitted_at=submitted_at,
                    )
                if on_manifest is not None:
                    on_manifest(manifest)
        except Exception as exc:
            log(f"失败: {type(exc).__name__}: {exc}")
            log(f"总耗时 {timing.elapsed(batch_start)}")
            print(timing.summary())
            return 1
        finally:
            try:
                ctx.close()
            except Exception:
                pass  # 浏览器被手动关掉时 close 会抛 TargetClosedError, 不影响结果

    if submit_only:
        return _report_submitted(results, skipped, build_failed, manifest, batch_start)

    ok = [item for item in results if item["状态"] == "已下载"]
    pending = [item for item in results if item["状态"] == "未生成"]
    bad = [item for item in results if item["状态"] not in ("已下载", "未生成")]
    print("\n===== 结果 =====")
    for item in ok:
        print(f"[OK] {item['任务']} 编号={item['编号']} {item['报告名称']}\n     -> {item['文件']}")
    for item in pending:
        print(f"[未生成] {item['任务']} 编号={item['编号']} {item['报告名称']}\n         {item['说明']}")
    for item in bad:
        print(f"[FAIL] {item['任务']} 编号={item['编号']} {item['报告名称']}\n       {item['说明']}")
    for item in skipped:
        print(f"[SKIP] {item['任务']} {item['说明']}")
    for item in build_failed:
        print(f"[FAIL] {item['任务']} {item['说明']}")

    log(
        f"下载 {len(ok)} 个, 未生成 {len(pending)} 个, 下载失败 {len(bad)} 个, "
        f"0 条跳过 {len(skipped)} 个, 建任务失败 {len(build_failed)} 个"
        + (f"; 任务清单: {manifest}" if manifest else "")
    )
    if pending:
        ids = ", ".join(f"{item['任务']}={item['编号']}" for item in pending if item["编号"])
        log(
            "未生成的任务已建在导出中心, 等它生成完可以直接下(不用重新建): "
            f'--download-ids "{ids}"'
        )
    log(f"总耗时 {timing.elapsed(batch_start)}")
    print(timing.summary())
    return 0 if not bad and not build_failed and not pending else 1
