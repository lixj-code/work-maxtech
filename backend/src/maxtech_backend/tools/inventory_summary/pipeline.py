"""库存表汇总的编排层: 定位文件 → 逐个读取(值+样式) → 按站点写一份 xlsx。

网页与 CLI 共用 :func:`build_report`;网页侧额外通过 RunContext 汇报阶段与进度。
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from maxtech_backend.tools.inventory_summary.constants import (
    EXCLUDE_OPERATORS,
    OUTPUT_PREFIX,
    PATTERN,
    SHEET_NAME,
    SITE_ORDER,
    output_name,
    parse_operators,
)
from maxtech_backend.tools.inventory_summary.reader import Table, read_table, site_from_filename
from maxtech_backend.tools.inventory_summary.writer import ReportWriter
from maxtech_backend.utils.files import glob_any
from maxtech_backend.utils.preflight import (
    file_item_from_path,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE = "站点库存表/库存监测"


# ---------------------------------------------------------------- 文件与顺序
def locate_files(input_dir: str | Path) -> list[Path]:
    """匹配 ``*库存-*.xlsx``, 排除本工具自己的产物。"""
    paths = glob_any(input_dir, (PATTERN,))
    return [path for path in paths if not path.name.startswith(OUTPUT_PREFIX)]


def order_sites(sites: Iterable[str]) -> list[str]:
    """参考产物的 sheet 顺序: US/JP/AE/SA/MX 在前, 其余按字母序。"""
    unique = {site for site in sites if site}
    known = [site for site in SITE_ORDER if site in unique]
    others = sorted(unique - set(known))
    return [*known, *others]


def _file_site_order(paths: list[Path]) -> list[Path]:
    """先按站点顺序, 同站点内按文件名。"""
    rank = {site: index for index, site in enumerate(SITE_ORDER)}

    def key(path: Path) -> tuple[int, str, str]:
        site = site_from_filename(path)
        return (rank.get(site, len(SITE_ORDER)), site, path.name)

    return sorted(paths, key=key)


def build_report(
    input_dir: str | Path,
    output_path: str | Path,
    *,
    exclude_operators: tuple[str, ...] = EXCLUDE_OPERATORS,
    on_file: Any | None = None,
    raise_if_cancelled: Any | None = None,
) -> tuple[Path, ReportWriter, list[Table]]:
    """读全部站点文件并落盘, 返回 (产物路径, writer, 各表读取结果)。"""
    paths = _file_site_order(locate_files(input_dir))
    if not paths:
        raise ValueError(f"{input_dir} 下没有找到「*库存-*.xlsx」文件")

    writer = ReportWriter(order_sites(site_from_filename(path) for path in paths))
    tables: list[Table] = []
    for index, path in enumerate(paths, start=1):
        if raise_if_cancelled is not None:
            raise_if_cancelled()
        table = read_table(path, sheet=SHEET_NAME, exclude_operators=exclude_operators)
        inserted = writer.append(table)
        tables.append(table)
        if on_file is not None:
            on_file(index, len(paths), table, inserted)

    writer.finalize()
    writer.save(output_path)
    return Path(output_path), writer, tables


# ---------------------------------------------------------------- 网页入口
def run(ctx: Any) -> None:
    stage = ctx.stage("read")
    raw_dir = ctx.inputs.get("input_dir")
    if not raw_dir:
        raise ValueError("没有指定库存表所在文件夹")
    folder = Path(str(raw_dir))
    paths = _file_site_order(locate_files(folder))
    if not paths:
        raise ValueError(f"{folder} 下没有找到「*库存-*.xlsx」文件")
    ctx.log(
        f"待汇总文件数: {len(paths)} · 站点: "
        f"{', '.join(order_sites(site_from_filename(p) for p in paths))}"
    )

    operators = parse_operators(ctx.inputs.get("exclude_ops"))
    if operators:
        ctx.log(f"排除的运营: {'、'.join(operators)}")

    total_in = 0
    total_kept = 0
    skipped_operator = 0
    skipped_empty = 0
    per_file: list[dict[str, Any]] = []

    def on_file(index: int, count: int, table: Table, inserted: int) -> None:
        nonlocal total_in, total_kept, skipped_operator, skipped_empty
        ctx.raise_if_cancelled()
        total_in += table.row_count + table.skipped_operator + table.skipped_empty
        total_kept += inserted
        skipped_operator += table.skipped_operator
        skipped_empty += table.skipped_empty
        stage.progress(
            index,
            count,
            unit="file",
            detail=f"{table.site} · {table.source.name} · 收 {inserted:,} 行",
        )
        per_file.append(
            {
                "站点": table.site,
                "文件": table.source.name,
                "原始行数": table.row_count + table.skipped_operator + table.skipped_empty,
                "汇总行数": inserted,
                "排除运营": table.skipped_operator,
            }
        )

    output_path = Path(ctx.output_dir) / output_name()
    _, writer, tables = build_report(
        folder,
        output_path,
        exclude_operators=operators,
        on_file=on_file,
        raise_if_cancelled=ctx.raise_if_cancelled,
    )
    stage.done(f"汇总 {total_kept:,} 行 · {len(writer.row_counts)} 个站点")

    stage = ctx.stage("write")
    missing = [
        f"{table.site}: {', '.join(table.missing_fields)}"
        for table in tables
        if table.missing_fields
    ]
    for line in missing:
        ctx.warn(f"源表缺列, 已留空: {line}")
    ctx.add_artifact(
        output_path,
        kind="result",
        description=(
            "「合并」sheet（全部站点，含站点列）+ 各站点 sheet，各 11 列；"
            "保留源表填充色、数字格式与批注"
        ),
    )
    stage.done(f"写出 {output_path.name}")

    ctx.set_summary(
        站点数=len(writer.row_counts),
        汇总行数=total_kept,
        合并表行数=writer.merged_row_count,
        排除运营行数=skipped_operator,
        空行数=skipped_empty,
        结果文件=output_path.name,
    )
    ctx.add_summary_group("各站点", per_file)


# ---------------------------------------------------------------- 预检
def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    paths = _file_site_order(locate_files(project)) if dir_ok else []
    items = [file_item_from_path(path, source=SOURCE) for path in paths]

    if dir_ok and paths:
        sites = order_sites(site_from_filename(path) for path in paths)
        message = f"找到 {len(paths)} 个站点库存文件 · 站点 {', '.join(sites)}"
        level = "ok"
    elif dir_ok:
        message = "未找到「*库存-*.xlsx」文件"
        level = "error"
    else:
        message = f"数据文件夹不存在:{project or '(未选择)'}"
        level = "error"

    warnings: list[str] = []
    duplicates = {
        site_from_filename(path): [
            p.name for p in paths if site_from_filename(p) == site_from_filename(path)
        ]
        for path in paths
    }
    for site, names in duplicates.items():
        if len(names) > 1:
            warnings.append(f"站点 {site} 有 {len(names)} 个文件, 会按文件名顺序追加到同一张 sheet")

    checks = [
        slot_check(
            "input_dir",
            ok=level == "ok",
            level=level,
            message=message,
            matched_files=items,
            missing_patterns=[] if paths else [PATTERN],
            missing_labels=[] if paths else ["站点库存表"],
        )
    ]
    summary = summarize_items(items)
    return report(
        ok=level == "ok",
        checks=checks,
        sources=[
            source_row(
                channel="各站点库存表",
                name="库存监测",
                patterns=[PATTERN],
                sheet=SHEET_NAME,
                files=items,
            )
        ],
        warnings=warnings,
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )
