"""奥特莱推荐-拆表 · 编排层: 人工算完的结果表 → 按「分组」拆成多个单表。

输入是结果表本身(不是 fba_inventory), 输出每人一份: 只要 A-AF 的结果值、不带公式、保留颜色。
定位规则: 指定了文件就用它; 否则取目录里最新的一份 `奥特莱推荐*.xlsx`
(排除统一字段产物与已拆出的文件)。
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

from openpyxl.utils import get_column_letter

from maxtech_backend.tools.outlet_split.constants import GROUP_HEADER, PATTERN, SHEET_NAME
from maxtech_backend.tools.outlet_split.split import (
    Sheet1,
    file_date,
    is_candidate,
    output_name,
    parse_date,
    read_sheet1,
    split_group_key,
    write_group,
)
from maxtech_backend.utils.files import glob_any
from maxtech_backend.utils.preflight import (
    file_item_from_path,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE = "奥特莱推荐结果表"


# ---------------------------------------------------------------- 定位输入
def locate_result(inputs: dict[str, Any]) -> tuple[Path, list[Path]]:
    """在「奥特莱推荐」文件夹里挑一份结果表, 返回 (选中的, 被忽略的其它候选)。"""
    raw_dir = inputs.get("input_dir")
    folder = Path(str(raw_dir)) if raw_dir else None
    if folder is None or not folder.is_dir():
        raise ValueError(f"数据文件夹不存在: {folder or '(未选择)'}")
    candidates = [path for path in glob_any(folder, (PATTERN,)) if is_candidate(path)]
    if not candidates:
        raise ValueError(f"{folder.name} 下没有找到 {PATTERN} 结果表")

    def sort_key(path: Path) -> tuple[str, float]:
        return (parse_date(path.stem) or "", path.stat().st_mtime)

    candidates.sort(key=sort_key, reverse=True)
    return candidates[0], candidates[1:]


# ---------------------------------------------------------------- 主流程
def run(ctx: Any) -> None:
    stage = ctx.stage("scan")
    source_path, others = locate_result(ctx.inputs)
    ctx.log(f"结果表: {source_path.name}")
    if others:
        ctx.warn("目录里还有其它候选, 只用最新的一份: " + "、".join(path.name for path in others))

    def on_read(done: int, total: int) -> None:
        ctx.raise_if_cancelled()
        stage.progress(
            done,
            total,
            unit="行",
            detail=f"读 {SHEET_NAME} · {done:,}/{total:,} 行",
        )

    sheet: Sheet1 = read_sheet1(source_path, progress=on_read)
    if sheet.group_index != 33:
        ctx.log(
            f"「{GROUP_HEADER}」列在第 {get_column_letter(sheet.group_index)} 列 "
            f"(按表头找, 不是写死的 AG)"
        )
    if sheet.blank_group_rows:
        ctx.warn(f"{sheet.blank_group_rows} 行「{GROUP_HEADER}」为空, 未拆出")
    stage.done(
        f"{sheet.rows_total:,} 行 · {len(sheet.groups)} 个分组 · "
        f"输出 A–{get_column_letter(sheet.output_cols)} 共 {sheet.output_cols} 列"
    )

    stage = ctx.stage("split")
    date = file_date(source_path)
    if not re.search(r"\d{4}", source_path.stem):
        ctx.warn(f"文件名里没有日期, 文件名的日期取修改时间: {date}")

    used: dict[str, int] = {}
    out_rows: list[dict[str, Any]] = []
    written = 0
    for index, (key, rows) in enumerate(sheet.groups.items(), start=1):
        ctx.raise_if_cancelled()
        name = output_name(key, date)
        if name in used:
            used[name] += 1
            name = f"{Path(name).stem}-{used[name]}.xlsx"
        else:
            used[name] = 1
        path = Path(ctx.output_dir) / name
        write_group(sheet, rows, path)
        written += 1
        country, city = split_group_key(key)
        out_rows.append(
            {"分组": key, "国家": country, "城市": city, "行数": len(rows), "文件": name}
        )
        ctx.add_artifact(
            path,
            kind="result",
            description=(
                f"{key} · {len(rows):,} 行 · Sheet1 A–{get_column_letter(sheet.output_cols)} "
                "的值(不带公式), 保留原表颜色与数字格式"
            ),
        )
        stage.progress(index, len(sheet.groups), unit="file", detail=f"{name} · {len(rows):,} 行")
    stage.done(f"拆出 {written} 个文件 · 日期 {date}")

    ctx.set_summary(
        源结果表=source_path.name,
        日期=date,
        结果行数=sheet.rows_total,
        分组数=len(sheet.groups),
        拆出文件数=written,
        输出列数=sheet.output_cols,
        **{"未分组行数": sheet.blank_group_rows},
    )
    if out_rows:
        ctx.add_summary_group("拆分文件", out_rows)


# ---------------------------------------------------------------- 预检
def _sources(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        source_row(
            channel="人工维护",
            name=f"奥特莱推荐结果表({SHEET_NAME})",
            patterns=[PATTERN],
            sheet=SHEET_NAME,
            files=items,
        )
    ]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只定位文件 + 看 sheet 名 + 读 <dimension> 估行数, 不解析表格内容。"""
    warnings: list[str] = []
    items: list[dict[str, Any]] = []
    level = "error"
    message = ""
    chosen: Path | None = None
    others: list[Path] = []
    try:
        chosen, others = locate_result(inputs)
    except ValueError as exc:
        message = str(exc)
    else:
        items = [file_item_from_path(chosen, source=SOURCE)]
        rows = items[0]["estimated_rows"]
        parts = [f"结果表: {chosen.name}"]
        if rows:
            parts.append(f"约 {rows:,} 行(不含表头)")
        parts.append(f"按「{GROUP_HEADER}」列拆成多张表")
        message = " · ".join(parts)
        level = "ok"

        names = sheet_names(chosen)
        if names and SHEET_NAME not in names:
            level = "error"
            message = f"{chosen.name} 里没有工作表「{SHEET_NAME}」(有: {'、'.join(names)})"
        if others:
            warnings.append("只拆最新的一份: " + "、".join(path.name for path in others))
        if parse_date(chosen.stem) is None:
            warnings.append(f"文件名里没有日期, 拆出的文件会用修改时间当日期: {chosen.name}")

    warnings.append(
        "工具读的是结果表**保存时的缓存值**: 结果表要先用 Excel/WPS 打开重算并保存, "
        "否则公式列(判断/利润等)会是空的"
    )
    warnings.append(
        "拆出的文件只有 A–AF 的结果值(不带公式)和颜色; "
        "原表的其它工作表、以及 AG 之后的粘贴块都不带出来"
    )

    checks = [
        slot_check(
            "input_dir",
            ok=level == "ok",
            level=level,
            message=message,
            matched_files=items,
            missing_patterns=[] if level == "ok" else [PATTERN],
            missing_labels=[] if level == "ok" else ["奥特莱推荐 结果表"],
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


def sheet_names(path: Path) -> list[str]:
    """只看 workbook.xml 的表名, 不解析数据(毫秒级)。"""
    try:
        with zipfile.ZipFile(path) as archive:
            xml = archive.read("xl/workbook.xml").decode("utf-8", "ignore")
    except (OSError, KeyError, zipfile.BadZipFile):
        return []
    return re.findall(r'<sheet[^>]*name="([^"]+)"', xml)
