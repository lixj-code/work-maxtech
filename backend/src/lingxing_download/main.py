"""lingxing_download 入口: 建导出任务 -> 等生成成功 -> 统一下载。

常用:
    python lingxing_download/main.py --tasks all
    python lingxing_download/main.py --tasks listing_all --perf-countries US,DE
    python lingxing_download/main.py --start 2026-11-02 --end 2026-12-01
    python lingxing_download/main.py --submit-only         # 只建任务, 打印 任务名=编号
    python lingxing_download/main.py --from-manifest logs/tasks_xxx.json  # 只补下载没拿到的
    python lingxing_download/main.py --bootstrap-profile   # 首次: 继承本机 Chrome 登录态
    python lingxing_download/main.py --probe listing       # 页面元素 dump
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from playwright.sync_api import sync_playwright

from lingxing_download import browser, export_center, probe, runner
from lingxing_download.config import (
    ALL,
    DOWNLOAD_CENTER_URL,
    LISTING_URL,
    PROFILE_DIR,
    TASKS,
)


def _parse_date(value: str) -> date:
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"日期格式应为 YYYY-MM-DD: {value}") from exc


def _parse_id_pairs(raw: str) -> list[tuple[str, str]]:
    """「任务名=编号,...」或「编号,...」-> [(任务名, 编号)]; 只给编号时任务名留空。"""
    pairs: list[tuple[str, str]] = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        task, _, task_id = part.partition("=")
        if task_id:
            pairs.append((task.strip(), task_id.strip()))
        else:
            pairs.append(("", part))
    return pairs


def _print_results(results: list[dict[str, str]], manifest) -> int:
    ok = [item for item in results if item["状态"] == "已下载"]
    bad = [item for item in results if item["状态"] != "已下载"]
    for item in ok:
        print(f"[OK] {item['任务']} 编号={item['编号']} {item['报告名称']}\n     -> {item['文件']}")
    for item in bad:
        print(f"[FAIL] {item['任务']} 编号={item['编号']} {item['说明']}")
    print(f"下载完成 {len(ok)} 个, 失败 {len(bad)} 个; 任务清单: {manifest}")
    return 0 if not bad else 1


def _print_manifest(results: list[dict[str, str]], manifest) -> int:
    """--from-manifest 收尾: 打印整份清单的最终状态(含之前已下载的), 方便确认还差什么。"""
    ok = [item for item in results if item["状态"] == "已下载"]
    pending = [item for item in results if item["状态"] == "未生成"]
    bad = [item for item in results if item["状态"] not in ("已下载", "未生成")]
    for item in ok:
        print(f"[OK] {item['任务']} 编号={item['编号']}\n     -> {item['文件']}")
    for item in bad:
        print(f"[FAIL] {item['任务']} 编号={item['编号']} {item['说明']}")
    for item in pending:
        print(f"[未生成] {item['任务']} 编号={item['编号']} {item['说明']}")
    print(
        f"清单共 {len(results)} 个: 已下载 {len(ok)}, 失败 {len(bad)}, 未生成 {len(pending)}; "
        f"任务清单: {manifest}"
    )
    return 0 if not bad and not pending else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m lingxing_download",
        description="领星 ERP 导出: 创建导出任务 -> 等生成成功 -> 统一下载",
    )
    parser.add_argument(
        "--tasks",
        default="all",
        help="逗号分隔的任务名, 或 all(默认); 可选: " + ", ".join(TASKS),
    )
    parser.add_argument("--start", type=_parse_date, help="日期范围开始(默认 t-2 往前推 30 天)")
    parser.add_argument("--end", type=_parse_date, help="日期范围结束(默认 t-2)")
    parser.add_argument(
        "--perf-countries",
        default=ALL,
        help="产品表现的国家代码(逗号分隔, 如 US,DE; 默认 ALL 全选)",
    )
    parser.add_argument(
        "--sites",
        help="逐站点建任务(逗号分隔), 每个站点单独一个 Listing 导出任务, "
        "如 'US,FR,UK,DE'; 筛选结果 0 条的站点自动跳过",
    )
    parser.add_argument(
        "--sales-sites",
        help="逐站点建「销量统计」任务(逗号分隔), 每个站点单独一个导出任务, 如 'US,DE,AU'; "
        "站点在 ERP 页面上选, 一个站点一个文件",
    )
    parser.add_argument("--download-dir", help="下载目录(默认用本机 Chrome 设置的下载目录)")
    parser.add_argument(
        "--profile-dir",
        default=str(PROFILE_DIR),
        help="Chrome 专用 profile 目录(默认 %(default)s)",
    )
    parser.add_argument("--headless", action="store_true", help="无头模式(首次登录前别用)")
    parser.add_argument("--manual", action="store_true", help="每次点导出前暂停, 人工核对页面设置")
    parser.add_argument("--slow", action="store_true", help="放慢每步动作(0.5s), 方便肉眼盯流程")
    parser.add_argument(
        "--timeout", type=int, default=1800, help="等导出任务生成的超时秒数(默认 %(default)s)"
    )
    parser.add_argument("--interval", type=int, default=20, help="轮询间隔秒数(默认 %(default)s)")
    parser.add_argument("--probe", choices=sorted(probe.PROBE_PAGES), help="只探测页面元素并退出")
    parser.add_argument("--check", action="store_true", help="定位自检: 打印各 XPath 命中数量, 不导出")
    parser.add_argument(
        "--center-dump",
        action="store_true",
        help="只打印导出中心真实结构(表头/行数/每行解析结果)并退出, 用于排查识别不到任务",
    )
    parser.add_argument(
        "--download-ids",
        help="兜底: 不建任务, 直接按编号下载, 如 'listing_us=2128423619844808706,listing_jp=2128423619844808707'",
    )
    parser.add_argument(
        "--submit-only",
        action="store_true",
        help="只建导出任务, 打印可复制的「任务名=编号」清单后退出(不等待生成、不下载)",
    )
    parser.add_argument(
        "--from-manifest",
        type=Path,
        metavar="logs/tasks_xxx.json",
        help="读上次的清单, 只补下载还没拿到的文件(文件名按清单里的任务配置和日期范围重建)",
    )
    parser.add_argument(
        "--rebuild-missing",
        action="store_true",
        help="补下载时把清单里「没认到编号」的条目按任务配置重建一遍再下(默认只跳过)",
    )
    parser.add_argument(
        "--bootstrap-profile",
        action="store_true",
        help="首次使用: 从本机 Chrome 复制 profile, 尝试继承登录态(需先退出 Chrome)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.bootstrap_profile:
        browser.bootstrap_profile(Path(args.profile_dir))
        return 0

    if args.check:
        with sync_playwright() as pw:
            ctx, page, _ = browser.launch(
                pw, profile_dir=Path(args.profile_dir), headless=args.headless
            )
            try:
                browser.ensure_logged_in(page, LISTING_URL, interactive=not args.headless)
                for page_name in ("listing", "performance"):
                    probe.check_locators(page, page_name)
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        return 0

    if args.probe:
        with sync_playwright() as pw:
            ctx, page, _ = browser.launch(
                pw, profile_dir=Path(args.profile_dir), headless=args.headless
            )
            try:
                browser.ensure_logged_in(
                    page, probe.PROBE_PAGES[args.probe], interactive=not args.headless
                )
                probe.probe(page, args.probe)
            finally:
                ctx.close()
        return 0

    if args.center_dump:
        with sync_playwright() as pw:
            ctx, page, _ = browser.launch(
                pw, profile_dir=Path(args.profile_dir), headless=args.headless
            )
            try:
                browser.ensure_logged_in(
                    page, DOWNLOAD_CENTER_URL, interactive=not args.headless
                )
                print(export_center.diagnose(page))
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        return 0

    if args.download_ids:
        pairs = _parse_id_pairs(args.download_ids)
        if not pairs:
            raise SystemExit(
                "--download-ids 格式: 任务名=编号,编号  例: listing_us=2128423619844808706"
            )
        with sync_playwright() as pw:
            ctx, page, target = browser.launch(
                pw,
                profile_dir=Path(args.profile_dir),
                download_dir=Path(args.download_dir) if args.download_dir else None,
                headless=args.headless,
                slow_mo=500 if args.slow else 0,
            )
            try:
                browser.ensure_logged_in(
                    page, DOWNLOAD_CENTER_URL, interactive=not args.headless
                )
                results, manifest = export_center.download_by_ids(page, pairs, target)
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        return _print_results(results, manifest)

    if args.from_manifest:
        if args.submit_only:
            raise SystemExit("--submit-only 和 --from-manifest 不能同时用")
        if not args.from_manifest.exists():
            raise SystemExit(f"找不到任务清单: {args.from_manifest}")
        with sync_playwright() as pw:
            ctx, page, target = browser.launch(
                pw,
                profile_dir=Path(args.profile_dir),
                download_dir=Path(args.download_dir) if args.download_dir else None,
                headless=args.headless,
                slow_mo=500 if args.slow else 0,
            )
            try:
                browser.ensure_logged_in(
                    page, DOWNLOAD_CENTER_URL, interactive=not args.headless
                )
                results, manifest = export_center.download_from_manifest(
                    page,
                    args.from_manifest,
                    target,
                    start=args.start,
                    end=args.end,
                    rebuild_missing=args.rebuild_missing,
                )
            finally:
                try:
                    ctx.close()
                except Exception:
                    pass
        return _print_manifest(results, manifest)

    if args.start and args.end and args.start > args.end:
        raise SystemExit("--start 不能晚于 --end")

    names = [name.strip() for name in args.tasks.split(",") if name.strip()]
    if args.sites and args.tasks != "all":
        print("[提示] 给了 --sites, --tasks 会被忽略(站点模式只跑 Listing)")
    if args.sales_sites:
        print(f"[提示] 给了 --sales-sites, 只跑销量统计: {args.sales_sites}")
    return runner.run(
        task_names=names,
        sites=args.sites,
        sales_sites=args.sales_sites,
        start=args.start,
        end=args.end,
        perf_countries=args.perf_countries,
        download_dir=Path(args.download_dir) if args.download_dir else None,
        profile_dir=Path(args.profile_dir),
        headless=args.headless,
        manual=args.manual,
        slow_mo=500 if args.slow else 0,
        timeout_s=args.timeout,
        interval_s=args.interval,
        submit_only=args.submit_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())
