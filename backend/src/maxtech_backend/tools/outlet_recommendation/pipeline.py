"""奥特莱推荐 · 编排层: 各站点 fba_inventory → 结果表要用的 20 列, 只留 Create Outlet deal。

本轮只做第一步(统一字段 + 筛行), 输出一块可直接粘贴进结果表 AF 列起的数据。
列序照用户字段字典: 前 3 列为派生列(国家&sku / 店铺 / 国家), 第 4 列起才是 文件名 / sku 等源字段。
后续两步(粘回结果表算结果、按规则拆成不同表)还没接进来, 见 docs/tools/outlet_recommendation.md。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.tools.outlet_recommendation.constants import (
    COMBINED_SHEET,
    DICT_SHEET,
    FIELD_ROWS,
    FILTER_VALUE,
    OUTPUT_COLS,
    OUTPUT_NAME,
    PATTERN,
    SITE_ORDER,
    SOURCE_COLS,
    UNMAPPED_SHEET,
)
from maxtech_backend.tools.outlet_recommendation.normalize import (
    Normalized,
    normalize_file,
    parse_site,
)
from maxtech_backend.utils.files import glob_any
from maxtech_backend.utils.preflight import (
    file_item_from_path,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE = "库存状况报告合并表"


def _sheet_name(site: str, used: dict[str, pd.DataFrame]) -> str:
    """站点做工作表名; 重名时加序号, 并压到 Excel 的 31 字上限。"""
    base = "".join("_" if ch in "[]:*?/\\" else ch for ch in site).strip() or "Sheet1"
    name = base[:31]
    if name not in used:
        return name
    index = 2
    while f"{name[:28]}-{index}" in used:
        index += 1
    return f"{name[:28]}-{index}"


def _dictionary(results: list[Normalized], sites: list[str]) -> pd.DataFrame:
    """字段字典: 结果列 → 原始列名 → 各站点实际列名 → 备注。

    行序与用户改定的「字段字典」表一致(20 行); 前 3 行是结果表从 `文件名` 派生的列,
    源文件里没有对应列, 各站点列一律留空。
    """
    per_site = {site: next(item.mapping for item in results if item.site == site) for site in sites}
    rows: list[dict[str, Any]] = []
    for result_col, canonical, note, derived in FIELD_ROWS:
        row: dict[str, Any] = {"结果列": result_col, "原始列名": canonical}
        for site in sites:
            row[site] = "" if derived or not canonical else per_site[site].get(canonical, "")
        row["备注"] = note
        rows.append(row)
    return pd.DataFrame(rows, columns=["结果列", "原始列名", *sites, "备注"])


def _unmapped(results: list[Normalized]) -> pd.DataFrame:
    rows = [
        {"站点": item.site, "文件": item.source.name, "原始列名": raw}
        for item in results
        for raw in item.unmapped
    ]
    return pd.DataFrame(rows, columns=["站点", "文件", "原始列名"])


def run(ctx: Any) -> None:
    stage = ctx.stage("normalize")
    raw_dir = ctx.inputs.get("input_dir")
    paths = [p for p in glob_any(raw_dir, (PATTERN,)) if "统一字段" not in p.name]
    if not paths:
        raise ValueError(f"未找到 {PATTERN} 文件")
    ctx.log(f"待统一字段的文件数: {len(paths)} · 只保留 {FILTER_VALUE} 的行")

    results: list[Normalized] = []
    for index, path in enumerate(paths, start=1):
        ctx.raise_if_cancelled()
        try:
            item = normalize_file(path)
        except (OSError, ValueError) as exc:
            ctx.warn(f"{path.name} 读取失败, 已跳过: {exc}")
            continue
        results.append(item)
        stage.progress(
            index,
            len(paths),
            unit="file",
            detail=f"{path.name} · {item.rows_in:,}→{item.rows_out:,} 行",
        )
    if not results:
        raise ValueError("没有可用的 fba_inventory 文件(全部读取失败)")

    # 同一站点多份文件(不同日期)上下拼接; 先出现的映射为准
    by_site: dict[str, list[Normalized]] = {}
    for item in results:
        by_site.setdefault(item.site, []).append(item)

    sheets: dict[str, pd.DataFrame] = {}
    site_rows: list[dict[str, Any]] = []
    ordered = sorted(
        by_site,
        key=lambda site: (
            SITE_ORDER.index(site) if site in SITE_ORDER else len(SITE_ORDER),
            site,
        ),
    )
    site_frames: list[pd.DataFrame] = []
    for site in ordered:
        items = by_site[site]
        frames = [item.frame for item in items]
        merged = frames[0] if len(frames) == 1 else pd.concat(frames, ignore_index=True)
        sheet = _sheet_name(site, sheets)
        sheets[sheet] = merged
        site_frames.append(merged)

        mapping = items[0].mapping
        for item in items[1:]:
            if item.mapping != mapping:
                ctx.warn(f"{item.source.name} 与同站点首个文件列结构不一致, 按列名对齐输出")
        missing = [col for col in SOURCE_COLS if col not in mapping]
        if missing:
            ctx.warn(f"{site} 没有这些输出列(留空): {missing}")
        if items[0].unmapped:
            ctx.warn(
                f"{site} 有 {len(items[0].unmapped)} 个原始列不认识, "
                f"见产物「{UNMAPPED_SHEET}」工作表"
            )
        if len(merged) == 0:
            ctx.warn(f"{site} 没有 {FILTER_VALUE} 的行, 分表为空")

        rows_in = sum(item.rows_in for item in items)
        site_rows.append(
            {
                "站点": site,
                "文件数": len(items),
                "原始行数": rows_in,
                "保留行数": int(len(merged)),
                "缺列数": len(missing),
                "未识别列数": len(items[0].unmapped),
            }
        )

    sites = ordered
    if site_frames:
        combined = pd.concat(site_frames, ignore_index=True)
        sheets = {COMBINED_SHEET: combined, **sheets}
    sheets[DICT_SHEET] = _dictionary(results, sites)
    unmapped_rows = _unmapped(results)
    if not unmapped_rows.empty:
        sheets[UNMAPPED_SHEET] = unmapped_rows

    total_in = sum(row["原始行数"] for row in site_rows)
    total_rows = sum(row["保留行数"] for row in site_rows)
    ctx.write_artifact(
        sheets,
        filename=OUTPUT_NAME,
        kind="result",
        description=(
            f"「{COMBINED_SHEET}」= {len(sites)} 个站点汇总一份 · {total_rows:,} 行, "
            f"{len(OUTPUT_COLS)} 列(前 3 列为派生的 国家&sku/店铺/国家), 只含 {FILTER_VALUE}; "
            "可整块粘贴到结果表 AF 列起(文件名那一列对齐 AF); 另附分表与字段字典"
        ),
    )
    stage.done(f"保留 {total_rows:,}/{total_in:,} 行 · {len(sites)} 个站点")

    ctx.set_summary(
        站点数=len(sites),
        文件数=len(results),
        原始行数=total_in,
        保留行数=total_rows,
        过滤掉行数=max(total_in - total_rows, 0),
        未识别列数=len(unmapped_rows),
    )
    if site_rows:
        ctx.add_summary_group("按站点", site_rows)


# ---------------------------------------------------------------- 预检
def _sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        source_row(channel="亚马逊后台", name="库存状况报告合并表", patterns=[PATTERN], files=items)
    ]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只列目录 + 读 sheet dimension 估行数, 不解析表格内容。"""
    warnings: list[str] = []
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    paths = glob_any(project, (PATTERN,)) if dir_ok and project is not None else []
    paths = [path for path in paths if "统一字段" not in path.name]
    items = [file_item_from_path(path, source=SOURCE) for path in paths]

    sites: list[str] = []
    unknown: list[str] = []
    for path in paths:
        parsed = parse_site(path.name)
        if parsed is None:
            unknown.append(path.name)
            continue
        if parsed[0] not in sites:
            sites.append(parsed[0])

    if dir_ok and paths:
        known = [item["estimated_rows"] for item in items if item["estimated_rows"] is not None]
        parts = [
            f"找到 {len(paths)} 个文件",
            f"{len(sites)} 个站点({'/'.join(sites)})" if sites else "",
        ]
        if known:
            parts.append(f"预计 {sum(known):,} 行(筛出 {FILTER_VALUE} 后会更少)")
        message = " · ".join(part for part in parts if part)
        level = "ok"
    elif dir_ok:
        message = f"未找到 {PATTERN} 文件"
        level = "error"
    else:
        message = f"数据文件夹不存在: {project or '(未选择)'}"
        level = "error"

    if unknown:
        warnings.append(
            f"{len(unknown)} 个文件名不含「fba_inventory 站点 日期」, "
            f"站点将取表内 marketplace 或文件名: {unknown}"
        )
    if not sites and paths:
        warnings.append("没有识别出任何站点, 请确认文件名形如「fba_inventory US 2026-12-08.xlsx」")
    if paths:
        warnings.append(f"只保留 {FILTER_VALUE} 的行, 其余 recommended-action 的行会被丢掉")

    checks = [
        slot_check(
            "input_dir",
            ok=level == "ok",
            level=level,
            message=message,
            matched_files=items,
            missing_patterns=[] if dir_ok and paths else [PATTERN],
            missing_labels=[] if dir_ok and paths else ["fba_inventory 合并产物"],
        )
    ]

    summary = summarize_items(items)
    return report(
        ok=level == "ok",
        checks=checks,
        sources=_sources(items),
        warnings=warnings,
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )
