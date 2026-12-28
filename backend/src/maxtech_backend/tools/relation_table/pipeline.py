"""合表成关系表的编排层: 定位文件 → 并行读取 → 分组清洗 → MSKU 汇总 → 写出。

输出 = 每个分组一张 sheet(列: 来源 + 8 个数据列) + 第一张「MSKU汇总」(组合键 + 8 个数据列)。
CLI 入口 relation_table/index.py 共用 loaders/summary 同一批函数。
公用库(shared_dirs)只读:项目文件夹里缺的来源才去公用库找(当前来源均放项目文件夹)。
"""

from __future__ import annotations

import datetime
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.tools.relation_table.constants import OUTPUT_PREFIX, SUMMARY_SHEET
from maxtech_backend.tools.relation_table.detail import build_detail
from maxtech_backend.tools.relation_table.loaders import load, locate
from maxtech_backend.tools.relation_table.sources import REGISTRY
from maxtech_backend.tools.relation_table.summary import build_summary
from maxtech_backend.utils.files import estimate_rows, expand_pattern, glob_any
from maxtech_backend.utils.preflight import (
    XLS_ROWS_WARNING,
    file_item,
    file_origin,
    report,
    slot_check,
    source_row,
    summarize_items,
)

MAX_PREFLIGHT_FILES = 200
# 来源类型数(同名不同 pattern 合并成一条),用于提示文案
_SOURCE_KINDS = len({(source.channel, source.name) for source in REGISTRY})


def _project_dir(ctx_inputs: dict[str, Any]) -> Path:
    value = ctx_inputs.get("input_dir")
    if not value:
        raise ValueError("请先选择项目文件夹")
    path = Path(value)
    if not path.is_dir():
        raise FileNotFoundError(f"目录不存在:{path}")
    return path


def _shared_dirs(options: dict[str, Any]) -> tuple[Path, ...]:
    raw = options.get("shared_dirs") or []
    dirs: list[Path] = []
    for item in raw:
        path = Path(str(item))
        if path.is_dir():
            dirs.append(path)
    return tuple(dirs)


def run(ctx: Any) -> None:
    project = _project_dir(ctx.inputs)
    shared = _shared_dirs(ctx.options)
    ctx.log(f"项目文件夹: {project}")
    if shared:
        ctx.log("公用库兜底: " + " ; ".join(str(path) for path in shared))

    # 1) 定位文件
    stage = ctx.stage("locate")
    missing: list[str] = []
    found = locate(project, shared, on_missing=missing.append)
    for message in missing:
        ctx.warn(message)
    total_sources = len(found)
    stage.detail(f"匹配 {total_sources} 个来源")
    stage.done(f"{total_sources} 个来源")

    # 2) 并行读取(工具内部 ThreadPool;这里按来源推进度)
    stage = ctx.stage("read_sources")
    source_stats: list[dict[str, Any]] = []
    done = 0

    def on_event(event: dict[str, Any]) -> None:
        nonlocal done
        done += 1
        stage.progress(
            done,
            total_sources,
            unit="source",
            detail=f"{event['channel']}/{event['name']}",
        )
        source_stats.append(
            {
                "来源": f"{event['channel']}/{event['name']}",
                "读取行数": event["raw_rows"],
                "去重后": event["kept_rows"],
                "耗时秒": event["elapsed_sec"],
            }
        )

    groups = load(found, on_event=on_event)
    stage.done()

    # 3) 分组清洗结果(读取时已清洗,这里只汇报,保证阶段语义与日志一致)
    stage = ctx.stage("clean")
    for name, frame in groups.items():
        ctx.log(f"[{name}] 清洗去重后 {len(frame):,} 行")
    stage.done(" · ".join(f"{name} {len(frame):,} 行" for name, frame in groups.items()))

    # 4) MSKU 汇总: 全部分组明细按优先级合并,主键 店铺+站点+MSKU,完整行整行优先 + 回查补空
    stage = ctx.stage("summary")
    all_detail = pd.concat(list(groups.values()), ignore_index=True)
    summary_frame, report = build_summary(all_detail)
    for line in str(report).splitlines():
        if line.strip():
            ctx.log(line)
    stage.done(f"主键 {len(summary_frame):,} 个")

    # 5) 写出: MSKU汇总在前,之后每个分组一张 sheet
    stage = ctx.stage("write")
    today = datetime.date.today().strftime("%Y.%m.%d")
    filename = f"{OUTPUT_PREFIX}-{today}.xlsx"
    sheets: dict[str, pd.DataFrame] = {SUMMARY_SHEET: summary_frame}
    sheets.update({name: build_detail(frame) for name, frame in groups.items()})
    ctx.write_artifact(
        sheets,
        filename=filename,
        description=(
            "MSKU汇总(店铺&MSKU 站点&MSKU + 8 个数据列) + "
            "各分组明细(店铺&MSKU 站点&MSKU 来源 + 8 个数据列)"
        ),
    )
    stage.done(filename)

    ctx.set_summary(
        MSKU主键数=int(len(summary_frame)),
        明细行数=int(len(all_detail)),
        分组数=int(len(groups)),
        来源数=int(total_sources),
    )
    if source_stats:
        ctx.add_summary_group("各来源", source_stats)


def _owner_source(filename: str) -> str | None:
    """这个文件名匹配哪个来源(不考虑 latest 规则);不匹配返回 None。"""
    lower = filename.lower()
    for source in REGISTRY:
        for pattern in source.patterns:
            if any(fnmatch(lower, candidate.lower()) for candidate in expand_pattern(pattern)):
                return source.name
    return None


def _source_rows(per_source: dict[tuple[str, str], list[dict]]) -> list[dict[str, Any]]:
    """把"每个来源有哪几个文件"整理成前端可直接渲染的就绪清单。

    顺序按工具侧 REGISTRY 的定义走(同名不同 pattern 的合并成一行),
    这样页面上的清单永远和实际读取逻辑一致。
    channel 直接取 REGISTRY(领星), 与数据准备页展示分组同源,
    否则前端按「渠道/来源名」对不上 key, 来源状态会一直显示「待检查」。
    """
    order: list[tuple[str, str]] = []
    specs: dict[tuple[str, str], dict[str, Any]] = {}
    for source in REGISTRY:
        key = (source.channel, source.name)
        spec = specs.get(key)
        if spec is None:
            order.append(key)
            specs[key] = {
                "channel": source.channel,
                "name": source.name,
                "patterns": list(source.patterns),
                "sheet": source.sheet or "",
                "latest": bool(source.latest),
            }
            continue
        for pattern in source.patterns:
            if pattern not in spec["patterns"]:
                spec["patterns"].append(pattern)

    return [source_row(**specs[key], files=per_source.get(key, [])) for key in order]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只列目录 + 读 xlsx 维度估行数,不解析数据(目标 500ms 内)。"""
    try:
        project = _project_dir(inputs)
    except (ValueError, FileNotFoundError) as exc:
        return report(
            ok=False,
            checks=[slot_check("input_dir", ok=False, message=str(exc))],
            sources=_source_rows({}),
            file_count=0,
        )

    dirs = [Path(item) for item in shared_dirs if Path(item).is_dir()]
    missing: list[str] = []
    found = locate(project, tuple(dirs), on_missing=missing.append)

    matched: list[dict[str, Any]] = []
    per_source: dict[tuple[str, str], list[dict[str, Any]]] = {}
    total_rows = 0
    unknown = 0
    formats: set[str] = set()
    for source, files in found:
        bucket = per_source.setdefault((source.channel, source.name), [])
        for path in files[:MAX_PREFLIGHT_FILES]:
            rows, estimated = estimate_rows(path)
            if rows is None:
                unknown += 1
            else:
                total_rows += rows
            suffix = path.suffix.lower().lstrip(".")
            formats.add(suffix)
            item = file_item(
                path,
                source=f"{source.channel}/{source.name}",
                origin=file_origin(path, project, dirs),
                rows=rows,
                estimated=estimated,
            )
            matched.append(item)
            bucket.append(item)

    sources = _source_rows(per_source)

    shared_count = sum(1 for item in matched if item["origin"] == "shared")
    ok = bool(matched)
    if not matched:
        message = "这个文件夹里没有匹配到任何来源文件"
    else:
        parts = [f"匹配 {len(matched)} 个文件"]
        if formats:
            parts.append("格式 " + "/".join(sorted(formats)))
        if total_rows:
            parts.append(f"预计 {total_rows:,} 行")
        if unknown:
            parts.append(f"{unknown} 个文件取不到行数(规模未知)")
        if shared_count:
            parts.append(f"{shared_count} 个来自公用库")
        message = " · ".join(parts)

    warnings = list(missing)
    # 目录里存在但没被读的文件,分两类说清: 完全不属来源 vs 属来源但按"只取最新"被跳过
    matched_paths = {item["path"] for item in matched}
    superseded: list[str] = []
    unmatched: list[str] = []
    for folder in [project, *dirs]:
        for path in glob_any(folder, ("*.xlsx", "*.xls", "*.csv")):
            if str(path) in matched_paths:
                continue
            owner = _owner_source(path.name)
            target = superseded if owner is not None else unmatched
            if path.name not in target:
                target.append(path.name)

    if superseded:
        preview = "、".join(superseded[:3]) + (" 等" if len(superseded) > 3 else "")
        owners = {_owner_source(name) for name in superseded}
        names = "、".join(sorted(item for item in owners if item))
        warnings.append(
            f"另有 {len(superseded)} 个文件属于「{names}」,"
            f"但按「只取最新一个」的规则被跳过:{preview}"
        )
    if unmatched:
        preview = "、".join(unmatched[:3]) + (" 等" if len(unmatched) > 3 else "")
        warnings.append(
            f"另有 {len(unmatched)} 个文件不属于这 {_SOURCE_KINDS} 类来源,本次不会读取:{preview}"
        )

    if any(item["format"] == "xls" for item in matched):
        warnings.append(XLS_ROWS_WARNING)

    return report(
        ok=ok,
        checks=[slot_check("input_dir", ok=ok, message=message, matched_files=matched)],
        sources=sources,
        warnings=warnings,
        file_count=len(matched),
        estimated_rows=summarize_items(matched)["estimated_rows"],
    )
