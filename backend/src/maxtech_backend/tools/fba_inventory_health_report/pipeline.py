"""库存状况报告: 按「站点 + 日期」把原始 TSV 合并成独立 xlsx。

原始文件是亚马逊后台「库存状况报告」导出的 TSV(Tab 分隔, 第一行表头), 文件名形如::

    AME-US-NA_库存状况报告_FBA Inventory Health Report_2026-10-28 00_00_00_
    2026-11-26 23_59_59_1795750735_28937.txt

规则:
- 站点 = 文件名第一个 ``_`` 前那段的第二段(``AME-US-NA`` -> ``US``)
- 店铺代号可能含连字符(如 ``PUR--AE``, 第一段 ``PUR--AE-AE``),
  分段后**先去掉空段**再取第二段(-> AE)
- 日期 = 文件名里最后一个时间戳(结束时间)的日期部分(``2026-11-26``)
- 同一「站点 + 日期」的多个店铺文件合并成一个 ``fba_inventory <站点> <日期>.xlsx``
- 输出第一列「文件名」记源文件名, 用于追溯每行来自哪个店铺文件
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.tools.fba_inventory_health_report.constants import PATTERN, SOURCE
from maxtech_backend.utils.files import glob_any
from maxtech_backend.utils.preflight import (
    file_item,
    report,
    slot_check,
    source_row,
    summarize_items,
)

# 文件名里的时间戳形如「2026-11-26 23_59_59」, 只取日期部分; 取最后一个 = 结束日期
_TS_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2}) \d{2}_\d{2}_\d{2}")


def parse_filename(name: str) -> tuple[str, str] | None:
    """从文件名解析 ``(站点, 日期)``; 解析不出返回 ``None``。

    店铺代号可能含连字符(PUR--AE -> 第一段 PUR--AE-AE), 所以分段后
    先去掉空段再取第二段作站点。
    """
    prefix = name.split("_", 1)[0]
    parts = [p for p in prefix.split("-") if p]
    if len(parts) < 2:
        return None
    site = parts[1]
    dates = _TS_DATE_RE.findall(name)
    if not dates:
        return None
    return site, dates[-1]


def _read_tsv(path: Path) -> pd.DataFrame:
    """读一个 TSV(第一行表头, Tab 分隔)。编码容错, 优先 utf-8。"""
    last: Exception | None = None
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return pd.read_csv(path, sep="\t", encoding=encoding)
        except UnicodeDecodeError as exc:
            last = exc
    raise ValueError(f"无法识别文件编码: {path}") from last


def run(ctx: Any) -> None:
    # 1) 解析文件名, 按「站点 + 日期」分组
    stage = ctx.stage("group")
    ctx.raise_if_cancelled()
    raw_dir = ctx.inputs.get("input_dir")
    paths = [p for p in glob_any(raw_dir, (PATTERN,))] if raw_dir else []
    if not paths:
        raise ValueError(f"未找到 {PATTERN} 文件")

    groups: dict[tuple[str, str], list[Path]] = defaultdict(list)
    skipped: list[str] = []
    for path in paths:
        parsed = parse_filename(path.name)
        if parsed is None:
            skipped.append(path.name)
            ctx.warn(f"无法从文件名解析站点/日期, 跳过: {path.name}")
            continue
        groups[parsed].append(path)
    stage.done(f"解析 {len(paths)} 个文件 → {len(groups)} 个「站点-日期」组")

    # 2) 每组合并成一个 xlsx, 第一列「文件名」
    stage = ctx.stage("merge")
    ctx.raise_if_cancelled()

    written: list[dict[str, Any]] = []
    total_rows = 0
    for (site, date), files in sorted(groups.items()):
        ctx.raise_if_cancelled()
        frames: list[pd.DataFrame] = []
        first_cols: list[str] | None = None
        for path in sorted(files, key=lambda p: p.name):
            frame = _read_tsv(path)
            if first_cols is None:
                first_cols = list(frame.columns)
            elif list(frame.columns) != first_cols:
                ctx.warn(f"{path.name} 的列结构与组内首个文件不一致, 仍按列名对齐合并")
            frame.insert(0, "文件名", path.name)
            frames.append(frame)

        merged = pd.concat(frames, ignore_index=True)
        filename = f"fba_inventory {site} {date}.xlsx"
        ctx.write_artifact(
            {"Sheet1": merged},
            filename=filename,
            kind="result",
            description=(
                f"{site} 站点 {date} 库存状况报告 · {len(files)} 个文件 "
                f"{len(merged):,} 行 · 第一列「文件名」为源文件"
            ),
        )
        total_rows += len(merged)
        written.append({"站点": site, "日期": date, "文件数": len(files), "合并行数": len(merged)})
        ctx.log(f"{filename}: {len(files)} 个文件 → {len(merged):,} 行")

    stage.done(f"合并 {total_rows:,} 行 → {len(written)} 个文件")

    ctx.set_summary(源文件数=len(paths), 输出文件数=len(written), 合并总行数=total_rows)
    if skipped:
        ctx.set_summary(跳过文件数=len(skipped))
    if written:
        ctx.add_summary_group("按站点-日期", written)


# ------------------------------------------------------------------ 预检
def _item(path: Path) -> dict[str, Any]:
    rows: int | None = None
    try:
        with open(path, "rb") as handle:
            rows = sum(1 for _ in handle) - 1  # 减表头
    except OSError:
        rows = None
    return file_item(path, source=SOURCE, origin="project", rows=rows, estimated=False)


def _sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [source_row(channel="亚马逊后台", name="库存状况报告", patterns=[PATTERN], files=items)]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只列目录 + 数行数, 不解析表格数据。"""
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    paths: list[Path] = []
    if project is not None and project.is_dir():
        paths = glob_any(project, (PATTERN,))
    items = [_item(path) for path in paths]

    if dir_ok and paths:
        known = [item["estimated_rows"] for item in items if item["estimated_rows"] is not None]
        total = sum(known)
        message = f"找到 {len(paths)} 个库存状况报告文件 · 预计 {total:,} 行"
        level = "ok"
    elif dir_ok:
        message = f"未找到 {PATTERN} 文件"
        level = "error"
    else:
        message = f"数据文件夹不存在: {project or '(未选择)'}"
        level = "error"

    checks = [
        slot_check(
            "input_dir",
            ok=level == "ok",
            level=level,
            message=message,
            matched_files=items,
            missing_patterns=[] if dir_ok and paths else [PATTERN],
            missing_labels=[] if dir_ok and paths else ["库存状况报告文件"],
        )
    ]

    summary = summarize_items(items)
    return report(
        ok=level == "ok",
        checks=checks,
        sources=_sources(items),
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )
