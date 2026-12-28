"""C类产品的编排层: 定位站点库存表 → 按表头取 MSKU/分类 → 汇总成一张清单。

速度优先: 每个文件先读 1 行表头定位列(各站点「分类」列的位置不一样, MX 在 76 列、EU 在 89 列),
再只取这两列, 其余 150+ 列一概不读。单个站点文件读取失败不中断整体, 日志点名后跳过。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from maxtech_backend.tools.c_product.constants import (
    CATEGORY_COLUMN,
    CATEGORY_KEYWORD,
    HEADER_ROW,
    MSKU_COLUMN,
    OUT_SHEET,
    OUTPUT_COLUMNS,
    OUTPUT_PREFIX,
    PATTERN,
    SHEET_NAME,
    SITE_ORDER,
    output_name,
)
from maxtech_backend.tools.inventory_summary.reader import site_from_filename
from maxtech_backend.utils.excel import ExcelTool
from maxtech_backend.utils.files import glob_any
from maxtech_backend.utils.preflight import (
    file_item_from_path,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE = "各站点库存表/库存监测"


def _project_dir(inputs: dict[str, Any]) -> Path:
    value = inputs.get("input_dir")
    if not value:
        raise ValueError("请先选择 C类产品文件夹")
    path = Path(str(value))
    if not path.is_dir():
        raise FileNotFoundError(f"目录不存在:{path}")
    return path


def _site_rank(path: Path) -> tuple[int, str, str]:
    """站点顺序按 ``SITE_ORDER``, 同站点按文件名。"""
    site = site_from_filename(path)
    rank = SITE_ORDER.index(site) if site in SITE_ORDER else len(SITE_ORDER)
    return rank, site, path.name


def locate(directory: str | Path) -> list[Path]:
    """匹配 ``*库存-*.xlsx``, 跳过本工具自己的产物。"""
    paths = [
        path for path in glob_any(directory, (PATTERN,)) if not path.name.startswith(OUTPUT_PREFIX)
    ]
    return sorted(paths, key=_site_rank)


def _norm(text: object) -> str:
    """表头比较口径: 去首尾空格、去全部空格(各站点表头偶尔带空格)。"""
    return str(text or "").strip().replace(" ", "")


def locate_columns(path: Path) -> tuple[str, str]:
    """按表头定位 MSKU / 分类, 返回源表里的真实列名。

    :raises ValueError: sheet 或列不存在 —— 直接报出实际列名, 不静默留空
    """
    with ExcelTool(path) as book:
        head = book.read_sheet(SHEET_NAME, nrows=1, header=HEADER_ROW)
    lookup: dict[str, str] = {}
    for name in head.columns:
        key = _norm(name)
        if key and key not in lookup:
            lookup[key] = str(name)
    missing = [label for label in (MSKU_COLUMN, CATEGORY_COLUMN) if _norm(label) not in lookup]
    if missing:
        raise ValueError(
            f"「{SHEET_NAME}」缺少列:{missing},实际包含 {[str(name) for name in head.columns[:20]]}"
        )
    return lookup[_norm(MSKU_COLUMN)], lookup[_norm(CATEGORY_COLUMN)]


def read_site(path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """读一个站点文件, 返回 (C 类产品清单, 统计)。

    :raises ValueError: sheet/列不存在或表是空的
    """
    msku_col, category_col = locate_columns(path)
    with ExcelTool(path) as book:
        raw = book.read_sheet(SHEET_NAME, usecols=[msku_col, category_col], header=HEADER_ROW)

    msku = raw[msku_col].fillna("").astype(str).str.strip()
    category = raw[category_col].fillna("").astype(str).str.strip()
    hit = msku.ne("") & category.str.contains(CATEGORY_KEYWORD, regex=False, na=False)

    site = site_from_filename(path)
    frame = pd.DataFrame({"站点": site, "分类": category[hit], "MSKU": msku[hit]}, dtype="object")[
        list(OUTPUT_COLUMNS)
    ].reset_index(drop=True)
    return frame, {
        "站点": site,
        "文件": path.name,
        "原始行数": int(len(raw)),
        "空MSKU": int(msku.eq("").sum()),
        "C类行数": int(len(frame)),
    }


def build(directory: str | Path) -> tuple[pd.DataFrame, list[dict[str, Any]], list[str], list[str]]:
    """读全部站点文件, 返回 (汇总表, 各站点统计, 缺失站点提示, 读取失败的文件)。"""
    folder = Path(str(directory))
    paths = locate(folder)
    if not paths:
        raise ValueError(f"{folder} 下没有找到库存表(需要 {PATTERN})")

    frames: list[pd.DataFrame] = []
    stats: list[dict[str, Any]] = []
    failed: list[str] = []
    for path in paths:
        try:
            frame, info = read_site(path)
        except Exception as exc:  # noqa: BLE001 - 单个站点读不了不影响其余站点出结果
            failed.append(f"{path.name}: {exc}")
            continue
        frames.append(frame)
        stats.append(info)
    if not frames:
        raise ValueError("所有站点文件都读取失败:" + "; ".join(failed))

    result = pd.concat(frames, ignore_index=True) if len(frames) > 1 else frames[0]
    result = result[list(OUTPUT_COLUMNS)].reset_index(drop=True)

    present = {info["站点"] for info in stats}
    missing = [f"{site}: 没找到 {site}库存*.xlsx" for site in SITE_ORDER if site not in present]
    return result, stats, missing, failed


def log_stats(ctx: Any, stats: list[dict[str, Any]]) -> None:
    for info in stats:
        ctx.log(
            f"[{info['站点']}] {info['文件']} · 读 {info['原始行数']:,} 行"
            f" → C类 {info['C类行数']:,} 行"
            f"(空 MSKU {info['空MSKU']})"
        )


# ---------------------------------------------------------------- 网页入口
def run(ctx: Any) -> None:
    folder = _project_dir(ctx.inputs)
    ctx.log(f"C类产品文件夹: {folder}")

    stage = ctx.stage("locate")
    paths = locate(folder)
    if not paths:
        raise ValueError(f"{folder} 下没有找到库存表(需要 {PATTERN})")
    present = {site_from_filename(path) for path in paths}
    for site in SITE_ORDER:
        if site not in present:
            ctx.warn(f"{site}: 没找到 {site}库存*.xlsx, 本次不含该站点")
    stage.done(f"{len(paths)} 个站点文件 · {', '.join(sorted(present))}")

    stage = ctx.stage("read")
    frames: list[pd.DataFrame] = []
    stats: list[dict[str, Any]] = []
    failed: list[str] = []
    for index, path in enumerate(paths, start=1):
        ctx.raise_if_cancelled()
        try:
            frame, info = read_site(path)
        except Exception as exc:  # noqa: BLE001 - 站点级容错, 与参考脚本一致
            ctx.warn(f"{path.name}: 读取失败({exc}), 已跳过该站点")
            failed.append(path.name)
            continue
        frames.append(frame)
        stats.append(info)
        stage.progress(
            index,
            len(paths),
            unit="file",
            detail=f"{info['站点']} · {path.name} · C类 {info['C类行数']:,} 行",
        )
    if not frames:
        raise ValueError("所有站点文件都读取失败, 没有可汇总的数据")
    result = pd.concat(frames, ignore_index=True)[list(OUTPUT_COLUMNS)].reset_index(drop=True)
    log_stats(ctx, stats)
    stage.done(f"C类 {len(result):,} 行 · {len(stats)} 个站点")

    stage = ctx.stage("write")
    filename = output_name()
    ctx.write_artifact(
        {OUT_SHEET: result},
        filename=filename,
        description=f"{OUT_SHEET}(站点 分类 MSKU)",
    )
    stage.done(filename)

    ctx.set_summary(
        站点数=len(stats),
        C类行数=len(result),
        源文件数=len(paths),
        失败站点数=len(failed),
        结果文件=filename,
    )
    ctx.add_summary_group("各站点", stats)


# ---------------------------------------------------------------- 预检
def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    raw_dir = inputs.get("input_dir")
    folder = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(folder is not None and folder.is_dir())
    paths = locate(folder) if dir_ok else []
    items = [file_item_from_path(path, source=SOURCE) for path in paths]
    present = {site_from_filename(path) for path in paths}

    if not dir_ok:
        message = f"文件夹不存在:{folder or '(未选择)'}"
        level = "error"
    elif not paths:
        message = f"未找到「{PATTERN}」"
        level = "error"
    else:
        missing_sites = [site for site in SITE_ORDER if site not in present]
        message = f"找到 {len(paths)} 个站点文件 · 站点 {', '.join(sorted(present))}"
        if missing_sites:
            message += f" · 缺 {', '.join(missing_sites)}"
        level = "ok"

    warnings: list[str] = []
    if dir_ok:
        for site in SITE_ORDER:
            if site not in present:
                warnings.append(f"{site}: 没找到 {site}库存*.xlsx, 本次不含该站点")
        duplicates: dict[str, list[str]] = {}
        for path in paths:
            duplicates.setdefault(site_from_filename(path), []).append(path.name)
        for site, names in duplicates.items():
            if len(names) > 1:
                warnings.append(f"站点 {site} 有 {len(names)} 个文件, 会全部读入并按文件名顺序拼接")

    summary = summarize_items(items)
    return report(
        ok=level == "ok",
        checks=[
            slot_check(
                "input_dir",
                ok=level == "ok",
                level=level,
                message=message,
                matched_files=items,
                missing_patterns=[] if paths else [PATTERN],
                missing_labels=[] if paths else ["站点库存表"],
            )
        ],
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
