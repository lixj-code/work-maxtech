"""库存库龄的编排层: 提取 → 合并，两个阶段一次跑完。

CLI 的两个脚本仍独立可用; 本模块只把它们共用的核心函数接到任务契约上。
关键约束: 合并阶段只使用本次 extract 返回的结果文件路径，绝不扫全目录，
避免把历史批次的处理结果混进来（设计 D7）。
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

from maxtech_backend.tools.fba_inventory.constants import MERGED_NAME, PATTERN
from maxtech_backend.tools.fba_inventory.merge_results import (
    SHEET_ROW_LIMIT,
    group_files,
    merge,
    row_count_via_zip,
)
from maxtech_backend.tools.fba_inventory.process_result import (
    OUT_SUFFIX,
    list_source_files,
    process_one,
)
from maxtech_backend.utils.files import estimate_rows, glob_any
from maxtech_backend.utils.preflight import (
    CSV_SHEET_WARNING,
    XLS_ROWS_WARNING,
    file_item,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE = "亚马逊后台/库存导出"
FORMATS = (".xlsx", ".xls", ".csv")


def run(ctx: Any) -> None:
    """两个阶段严格按 AppSpec.stages 顺序调用 ctx.stage()。"""
    # 1) 提取库龄并过滤
    stage = ctx.stage("extract")
    ctx.raise_if_cancelled()
    paths = [Path(str(item)) for item in list_source_files(ctx.inputs.get("input_dir"))]
    if not paths:
        raise ValueError(f"未找到 {PATTERN} 文件")
    ctx.log(f"待处理文件数: {len(paths)}")

    done = 0
    total_in = 0
    total_kept = 0
    per_file: list[dict[str, Any]] = []
    results: list[Path] = []
    output_dir = Path(ctx.output_dir)

    def on_file(name: str, rows_in: int, rows_kept: int, elapsed: float) -> None:
        nonlocal done, total_in, total_kept
        done += 1
        total_in += int(rows_in)
        total_kept += int(rows_kept)
        ctx.raise_if_cancelled()
        stage.progress(
            done,
            len(paths),
            unit="file",
            detail=f"{name} · {rows_in:,}→{rows_kept:,}",
        )
        per_file.append(
            {
                "文件名": name,
                "原始行数": int(rows_in),
                "保留行数": int(rows_kept),
                "耗时秒": round(float(elapsed), 1),
            }
        )

    for path in paths:
        ctx.raise_if_cancelled()
        process_one(path, out_dir=output_dir, on_file=on_file)
        produced = output_dir / (path.stem + OUT_SUFFIX)
        final = ctx.write_artifact(
            produced,
            filename=produced.name,
            kind="intermediate",
            description="逐文件提取 18 列 + 合计，仅保留 合计>0 的行",
        )
        results.append(Path(final))
    stage.done(f"保留 {total_kept:,}/{total_in:,} 行")

    # 2) 合并（可选）
    stage = ctx.stage("merge")
    do_merge = bool(ctx.inputs.get("merge", True))
    merge_info: dict[str, Any] = {}
    if not do_merge:
        stage.skip("未勾选合并，只做提取")
    else:
        ctx.raise_if_cancelled()
        if not results:
            raise ValueError("没有可合并的处理结果文件")
        files = [str(path) for path in results]  # 只传本次运行生成的路径
        counts = [row_count_via_zip(path) for path in files]
        total = sum(counts)
        groups = group_files(files, counts)
        sheet_rows = [
            sum(count for f, count in zip(files, counts, strict=True) if f in group)
            for group in groups
        ]
        merge_info = {
            "合并总行数": total,
            "sheet数": len(groups),
            "单表上限占比": f"{total:,} / 1,048,576",
            "各sheet行数": ", ".join(f"{rows:,}" for rows in sheet_rows),
        }
        ctx.log(f"合并总行数: {total:,} · 拆 {len(groups)} 个 sheet · 各组 {sheet_rows}")

        def on_merge_file(index: int, count: int, name: str, rows: int) -> None:
            ctx.raise_if_cancelled()
            stage.progress(index, count, unit="file", detail=f"{name} · {rows:,} 行")

        partial = output_dir / (MERGED_NAME + ".partial")
        # worker 是 daemon 进程，不能再 spawn 子进程；网站侧顺序读，CLI 仍并行
        merge(files, partial, on_file=on_merge_file, parallel=False)
        ctx.write_artifact(
            partial,
            filename=MERGED_NAME,
            kind="result",
            description=f"按 {SHEET_ROW_LIMIT:,} 数据行/sheet 分片，列序 = 18 列 + 合计",
        )
        stage.done(f"合并 {total:,} 行 → {len(groups)} 个 sheet")

    ctx.set_summary(
        源文件数=len(paths),
        原始行数=total_in,
        保留行数=total_kept,
        过滤掉行数=max(total_in - total_kept, 0),
    )
    if merge_info:
        ctx.set_summary(**merge_info)
    if per_file:
        ctx.add_summary_group("逐文件处理", per_file)


# ---------------------------------------------------------------- 预检
def _item(path: Path) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        try:
            rows, estimated = row_count_via_zip(str(path)), False
        except (OSError, KeyError, IndexError, ValueError, zipfile.BadZipFile):
            # BadZipFile 不是 OSError 子类: 损坏/未写完的文件曾让预检直接 500
            rows, estimated = None, False
    elif suffix == ".csv":
        rows, estimated = estimate_rows(path)
    else:
        rows, estimated = None, False
    return file_item(path, source=SOURCE, origin="project", rows=rows, estimated=estimated)


def _sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [source_row(channel="亚马逊后台", name="库存导出", patterns=[PATTERN], files=items)]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只列目录 + 读 sheet XML dimension，不解析表格数据。"""
    warnings: list[str] = []
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    paths: list[Path] = []
    if dir_ok:
        paths = [path for path in glob_any(project, (PATTERN,)) if "处理结果" not in path.name]
    items = [_item(path) for path in paths]

    if dir_ok and paths:
        known = [item["estimated_rows"] for item in items if item["estimated_rows"] is not None]
        total = sum(known)
        parts = [f"找到 {len(paths)} 个库存导出文件"]
        if known:
            parts.append(f"预计 {total:,} 行")
        if len(known) < len(items):
            parts.append(f"{len(items) - len(known)} 个文件规模未知")
        message = " · ".join(parts)
        level = "ok"
    elif dir_ok:
        message = f"未找到 {PATTERN} 文件"
        level = "error"
    else:
        message = f"数据文件夹不存在:{project or '(未选择)'}"
        level = "error"

    checks = [
        slot_check(
            "input_dir",
            ok=level == "ok",
            level=level,
            message=message,
            matched_files=items,
            missing_patterns=[] if dir_ok and paths else [PATTERN],
            missing_labels=[] if dir_ok and paths else ["库存导出文件"],
        )
    ]

    formats = {item["format"] for item in items}
    if "csv" in formats:
        warnings.append(CSV_SHEET_WARNING)
    if "xls" in formats:
        warnings.append(XLS_ROWS_WARNING)

    known = [item["estimated_rows"] for item in items if item["estimated_rows"] is not None]
    total = sum(known)
    if inputs.get("merge") and known:
        merged = total + 1  # 含表头
        if merged > SHEET_ROW_LIMIT:
            sheets = -(-merged // 1_048_576)
            warnings.append(
                f"预计合并后 {merged:,} 行，超过单表上限，将拆 {sheets} 个 sheet"
                "（实际按文件整块分组，以运行结果为准）"
            )
    if known and total == 0:
        warnings.append("这些文件预计没有数据行，合并结果可能只有表头")

    summary = summarize_items(items)
    return report(
        ok=level == "ok",
        checks=checks,
        sources=_sources(items),
        warnings=warnings,
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )
