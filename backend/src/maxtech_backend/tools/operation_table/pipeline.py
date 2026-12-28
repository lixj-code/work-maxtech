"""运营表的编排层: 定位源文件 → 按声明取列 → 写成一页一张 sheet。

速度优先: 每个文件只解析一遍、只留声明里的列; 各张结果表相互独立(不做 join),
直接就是 EXCEL 里 VLOOKUP 用的底座。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.tools.operation_table.constants import SOURCES, Source, output_name
from maxtech_backend.utils.excel import ExcelTool
from maxtech_backend.utils.files import estimate_rows, find_latest, glob_any
from maxtech_backend.utils.preflight import (
    file_item,
    report,
    slot_check,
    source_row,
    summarize_items,
)

CONFLICT_PREVIEW = 3  # 日志里列几个冲突主键举例


def _project_dir(inputs: dict[str, Any]) -> Path:
    value = inputs.get("input_dir")
    if not value:
        raise ValueError("请先选择运营表文件夹")
    path = Path(str(value))
    if not path.is_dir():
        raise FileNotFoundError(f"目录不存在:{path}")
    return path


def _need_hint() -> str:
    return " / ".join("、".join(source.patterns) for source in SOURCES)


def locate(directory: Path) -> list[tuple[Source, list[Path]]]:
    """定位每个来源的文件: ``all_files`` 取全部匹配(一站一份), 否则只取最新一个。"""
    found: list[tuple[Source, list[Path]]] = []
    for source in SOURCES:
        paths: list[Path] = []
        if source.all_files:
            for pattern in source.patterns:
                paths.extend(glob_any(directory, (pattern,)))
        else:
            for pattern in source.patterns:
                try:
                    paths.append(find_latest(directory, pattern))
                except FileNotFoundError:
                    continue
            if len(paths) > 1:
                paths = [max(paths, key=lambda item: item.stat().st_mtime)]
        if not paths:
            continue
        # 同一文件被多个 pattern 命中时只留一份, 顺序固定, 保证结果可复现
        unique: dict[str, Path] = {}
        for path in paths:
            unique.setdefault(path.name, path)
        found.append((source, sorted(unique.values(), key=lambda item: item.name)))
    return found


def _read_one(source: Source, path: Path) -> pd.DataFrame:
    """读一个文件, 只取声明的列并按产物列名重排。

    :raises ValueError: sheet 或列不存在 —— 直接报出实际列名, 不静默留空
    """
    with ExcelTool(path) as book:
        sheet = source.sheet or book.sheet_names()[0]
        raw = book.read_sheet(
            sheet,
            usecols=[column.src for column in source.columns],
            header=source.header,
        )
    data = {}
    for column in source.columns:
        series = raw[column.src]
        if not column.numeric:
            series = series.fillna("").astype(str).str.strip()
        data[column.name] = series
    return pd.DataFrame(data)


def read_source(source: Source, paths: list[Path]) -> tuple[pd.DataFrame, dict[str, Any]]:
    """读一个来源(可能多个文件), 丢空行、转数值、按主键去重, 返回结果与统计。"""
    frames = [_read_one(source, path) for path in paths]
    frame = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
    raw_rows = len(frame)

    if source.blank_drop:
        keep = pd.Series(True, index=frame.index)
        for name in source.blank_drop:
            column = frame[name]
            keep &= ~(column.isna() | (column.astype(str).str.strip() == ""))
        frame = frame[keep]
    blank_dropped = raw_rows - len(frame)

    not_number = 0
    for column in source.columns:
        if not column.numeric:
            continue
        before = int(frame[column.name].isna().sum())
        values = pd.to_numeric(frame[column.name], errors="coerce")
        not_number += int(values.isna().sum()) - before
        frame[column.name] = values

    duplicate = 0
    conflicts: list[str] = []
    if source.key:
        duplicate = int(frame.duplicated(subset=list(source.key)).sum())
        if duplicate and source.value_cols:
            text = frame[list(source.value_cols)].apply(
                lambda column: column.fillna("").astype(str)
            )
            signature = text.agg("|".join, axis=1)
            counts = (
                frame.assign(_sig=signature)
                .groupby(list(source.key), dropna=False)["_sig"]
                .nunique()
            )
            conflicts = [
                "|".join(str(part) for part in key) if isinstance(key, tuple) else str(key)
                for key, value in counts.items()
                if value > 1
            ]
        frame = frame.drop_duplicates(subset=list(source.key), keep="first")
    frame = frame.reset_index(drop=True)

    label = paths[0].name if len(paths) == 1 else f"{paths[0].name} 等 {len(paths)} 个文件"
    return frame, {
        "来源": f"{source.channel}/{source.name}",
        "文件": label,
        "原始行数": raw_rows,
        "结果行数": len(frame),
        "空值跳过": blank_dropped,
        "非数值": not_number,
        "重复": duplicate,
        "冲突": conflicts,
    }


def build(directory: str | Path) -> tuple[dict[str, pd.DataFrame], list[dict[str, Any]], list[str]]:
    """读全部来源, 返回 (``{sheet 名: 表}``, 各来源统计, 缺失来源提示)。"""
    folder = Path(str(directory))
    missing: list[str] = []
    found = locate(folder)
    present = {source.name for source, _ in found}
    for source in SOURCES:
        if source.name not in present:
            missing.append(
                f"[{source.channel}] {source.name}: 未找到匹配 "
                f"{' / '.join(source.patterns)} 的文件,"
                f"本次不出「{source.out_sheet}」这张 sheet"
            )
    if not found:
        raise ValueError(f"{folder} 下没有找到任何源文件(需要 {_need_hint()})")

    sheets: dict[str, pd.DataFrame] = {}
    stats: list[dict[str, Any]] = []
    for source, paths in found:
        frame, info = read_source(source, paths)
        sheets[source.out_sheet] = frame
        stats.append(info)
    return sheets, stats, missing


def log_stats(ctx: Any, stats: list[dict[str, Any]]) -> None:
    """把每个来源的行数变化与冲突主键写进任务日志。"""
    for info in stats:
        ctx.log(
            f"[{info['来源']}] {info['文件']} · 读 {info['原始行数']:,} 行"
            f" → {info['结果行数']:,} 行"
            f"(空值 {info['空值跳过']} · 非数值 {info['非数值']} · 重复 {info['重复']})"
        )
        conflict = info["冲突"]
        if conflict:
            preview = "、".join(conflict[:CONFLICT_PREVIEW])
            suffix = " 等" if len(conflict) > CONFLICT_PREVIEW else ""
            ctx.warn(
                f"[{info['来源']}] {len(conflict)} 个主键有多条不同取值, "
                f"已保留第一条:{preview}{suffix}"
            )


# ---------------------------------------------------------------- 网页入口
def run(ctx: Any) -> None:
    project = _project_dir(ctx.inputs)
    ctx.log(f"运营表文件夹: {project}")

    stage = ctx.stage("locate")
    found = locate(project)
    if not found:
        raise ValueError(f"{project} 下没有找到任何源文件(需要 {_need_hint()})")
    for source in SOURCES:
        if source.name not in {item.name for item, _ in found}:
            ctx.warn(
                f"[{source.channel}] {source.name}: 未找到文件, 本次不出「{source.out_sheet}」"
            )
    stage.done(
        " · ".join(
            f"{source.name} {len(paths)} 个文件"
            if len(paths) > 1
            else f"{source.name} {paths[0].name}"
            for source, paths in found
        )
    )

    stage = ctx.stage("read")
    sheets: dict[str, pd.DataFrame] = {}
    stats: list[dict[str, Any]] = []
    for index, (source, paths) in enumerate(found, start=1):
        ctx.raise_if_cancelled()
        frame, info = read_source(source, paths)
        sheets[source.out_sheet] = frame
        stats.append(info)
        stage.progress(
            index,
            len(found),
            unit="source",
            detail=f"{source.name} → {source.out_sheet} {len(frame):,} 行",
        )
    log_stats(ctx, stats)
    stage.done(" · ".join(f"{name} {len(frame):,} 行" for name, frame in sheets.items()))

    stage = ctx.stage("write")
    filename = output_name()
    ctx.write_artifact(
        sheets,
        filename=filename,
        description=" · ".join(
            f"{source.out_sheet}({' '.join(column.name for column in source.columns)})"
            for source in SOURCES
            if source.out_sheet in sheets
        ),
    )
    stage.done(filename)

    ctx.set_summary(
        **{f"{name}行数": int(len(frame)) for name, frame in sheets.items()},
        来源文件数=sum(len(paths) for _, paths in found),
        结果文件=filename,
    )
    if stats:
        ctx.add_summary_group("各来源", stats)


# ---------------------------------------------------------------- 预检
def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    found = locate(project) if dir_ok else []

    per_source: dict[str, list[dict[str, Any]]] = {}
    items: list[dict[str, Any]] = []
    for source, paths in found:
        bucket: list[dict[str, Any]] = []
        for path in paths:
            rows, estimated = estimate_rows(path)
            item = file_item(
                path,
                source=f"{source.channel}/{source.name}",
                origin="project",
                rows=rows,
                estimated=estimated,
            )
            items.append(item)
            bucket.append(item)
        per_source[source.name] = bucket

    sources = [
        source_row(
            channel=source.channel,
            name=source.name,
            patterns=list(source.patterns),
            sheet=source.sheet,
            files=per_source.get(source.name, []),
        )
        for source in SOURCES
    ]

    missing = [source for source in SOURCES if source.name not in per_source]
    if not dir_ok:
        message = f"文件夹不存在:{project or '(未选择)'}"
    elif missing:
        message = "缺 " + "、".join(f"{source.name}「{source.out_sheet}」" for source in missing)
    else:
        message = f"找到 {len(items)} 个源文件, {len(SOURCES)} 张结果表都能出"

    warnings = (
        [
            f"未找到「{source.name}」({source.sheet or '首张 sheet'})对应的文件,"
            f"本次不会出「{source.out_sheet}」"
            for source in missing
        ]
        if dir_ok
        else []
    )

    summary = summarize_items(items)
    return report(
        ok=bool(items) and not missing,
        checks=[
            slot_check(
                "input_dir",
                ok=bool(items) and not missing,
                message=message,
                matched_files=items,
                missing_patterns=[]
                if not missing
                else [pattern for source in missing for pattern in source.patterns],
                missing_labels=[] if not missing else [source.out_sheet for source in missing],
            )
        ],
        sources=sources,
        warnings=warnings,
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )
