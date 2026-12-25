"""销量对比的编排层: 定位 → 关系表 → 销售文件清洗 → 对比 → 写出。

CLI 入口 sales_comparison/index.py 保持不变, 两套共用 adapters/processor 的业务函数。
数据源差异(积加「销售表现」/ 领星「产品表现」)由 ``adapters.SalesProfile`` 描述,
本模块按传入的 profile 换 pattern / 工作表 / 归一函数, 清洗规则、列序与 sheet 结构不变。
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from maxtech_backend.tools.sales_comparison.adapters import (
    DEFAULT_PROFILE,
    SalesFrameReader,
    SalesProfile,
    relation_from_excel,
)
from maxtech_backend.tools.sales_comparison.constants import (
    DUMP_NAME,
    FORMATS,
    LEGACY_PATTERN,
    RELATION_PATTERN,
    RESULT_NAME,
)
from maxtech_backend.tools.sales_comparison.processor import compare
from maxtech_backend.utils.files import estimate_rows, glob_any, is_within
from maxtech_backend.utils.preflight import (
    CSV_SHEET_WARNING,
    XLS_ROWS_WARNING,
    append_warning,
    file_item,
    file_origin,
    report,
    slot_check,
    source_row,
    summarize_items,
)

SOURCE_RELATION = "上游人工表/关系表"


def _sales_source(profile: SalesProfile) -> str:
    """预检里的来源标记: 「积加/销售表现」「领星/产品表现」。"""
    return f"{profile.channel}/{profile.label}"


def _directory(inputs: dict[str, Any]) -> Path:
    value = inputs.get("input_dir")
    if not value:
        raise ValueError("请先选择数据文件夹")
    path = Path(str(value))
    if not path.is_dir():
        raise FileNotFoundError(f"目录不存在:{path}")
    return path


def pick_relation(directory: Path, explicit: str | None = None) -> Path:
    """定位关系表: 只认数据文件夹里的那一份, 多份直接报错, 不按修改时间猜。

    ``explicit`` 只给命令行 ``--relation`` 用; 网页端没有「另选」入口, 一律走目录。
    """
    if not directory.is_dir():
        raise ValueError(f"数据文件夹不存在:{directory}")
    if explicit:
        relation = Path(str(explicit)).expanduser()
        if not relation.is_absolute():
            relation = directory / relation  # 只给文件名时按输入目录解析
        if not relation.is_file():
            raise ValueError(f"关系表文件不存在:{relation}")
        if relation.suffix.lower() not in FORMATS:
            raise ValueError(f"关系表只支持 {' / '.join(FORMATS)}:{relation}")
        if not is_within(relation, directory):
            raise ValueError(
                f"关系表必须放在数据文件夹里:{directory}\n实际选中 {relation}\n"
                "工具只读输入目录, 不从别的目录取数"
            )
        return relation
    candidates = glob_any(directory, (RELATION_PATTERN,))
    if not candidates:
        raise ValueError(f"{directory} 下找不到匹配 {RELATION_PATTERN} 的文件")
    if len(candidates) > 1:
        names = "\n".join(f"  - {path.name}" for path in candidates)
        raise ValueError(
            f"数据文件夹里有 {len(candidates)} 份关系表, 请只保留一份"
            f"(不按修改时间自动挑选, 页面也不支持另选):\n{names}"
        )
    return candidates[0]


def _resolve_sources(
    inputs: dict[str, Any], profile: SalesProfile = DEFAULT_PROFILE
) -> tuple[Path, list[Path]]:
    """定位关系表与销售文件: 只读输入目录, 不接上游产物、不跨目录取数。

    关系表: 目录里必须恰好一份 关系表-*.xlsx, 多份直接报错
    销售文件: 目录里全部 profile.pattern
    """
    directory = _directory(inputs)
    relation = pick_relation(directory)
    sales = glob_any(directory, (profile.pattern,))
    if not sales:
        raise ValueError(f"{directory} 下找不到匹配 {profile.pattern} 的文件")
    return relation, sales


def run(ctx: Any, *, profile: SalesProfile = DEFAULT_PROFILE) -> None:
    """五个阶段严格按 AppSpec.stages 顺序调用 ctx.stage()。"""
    # 1) 定位
    stage = ctx.stage("locate")
    ctx.raise_if_cancelled()
    relation, sales = _resolve_sources(ctx.inputs, profile)
    ctx.log(f"关系表: {relation}")
    ctx.log(f"{profile.label}文件 ({len(sales)} 个):")
    for path in sales:
        ctx.log(f"  - {path.name}")
    stage.detail(f"关系表 {relation.name} · {profile.label} {len(sales)} 个")
    stage.done(f"关系表 {relation.name} · {profile.label} {len(sales)} 个")

    # 2) 关系表
    stage = ctx.stage("relation")
    ctx.raise_if_cancelled()
    # 销售文件与关系表互不依赖: 关系表阶段就开始在后台读销售文件, 两个阶段并行起来
    reader = SalesFrameReader(sales, profile=profile)
    try:
        relation_df = relation_from_excel(relation)
    except BaseException:
        reader.cancel()
        raise
    ctx.log(f"关系表 {len(relation_df):,} 行")
    stage.done(f"关系表 {len(relation_df):,} 行")

    # 3) 销售文件读取 + 匹配清洗
    stage = ctx.stage("sales")
    ctx.raise_if_cancelled()
    dump = True  # 匹配明细固定输出, 页面没有开关
    stats: list[dict[str, Any]] = []
    last_tick = time.perf_counter()
    total = len(sales)

    def on_file(index: int, count: int, name: str, rows_in: int, rows_kept: int) -> None:
        nonlocal last_tick
        ctx.raise_if_cancelled()
        now = time.perf_counter()
        elapsed = now - last_tick
        last_tick = now
        stage.progress(
            index,
            count,
            unit="file",
            detail=f"{name} · {rows_in:,}→{rows_kept:,}",
        )
        stats.append(
            {
                "文件名": name,
                "原始行数": int(rows_in),
                "进入对比行数": int(rows_kept),
                "耗时秒": round(elapsed, 1),
            }
        )

    rows, matched = reader.load(
        relation_df, want_dump=dump, on_file=on_file
    )
    stage.done(f"{len(rows):,} 行进入对比")

    # 4) 对比计算
    stage = ctx.stage("compare")
    ctx.raise_if_cancelled()
    result = compare(rows)
    for name, frame in result.items():
        ctx.log(f"[{name}] {frame.shape[0]:,} 行 x {frame.shape[1]} 列")
    stage.done(f"{len(result)} 个 sheet")

    # 5) 写出
    stage = ctx.stage("write")
    ctx.raise_if_cancelled()
    ctx.write_artifact(
        result,
        filename=RESULT_NAME,
        description="深圳/其他 × 重点关注_环比/同比 + 辅助表，共 6 个 sheet",
    )
    if dump and matched is not None:
        ctx.write_artifact(
            {"匹配明细": matched},
            filename=DUMP_NAME,
            kind="dump",
            description="删除原因 / 状态 / 来源文件，便于人工核对",
        )
    stage.done("结果 + 匹配明细" if dump and matched is not None else "结果")

    raw_rows = sum(int(item["原始行数"]) for item in stats)
    kept_rows = len(rows)
    shenzhen = sum(1 for row in rows if row.组别 == "深圳")
    ctx.set_summary(
        关系表文件=relation.name,
        **{f"{profile.label}文件数": total},
        原始行数=raw_rows,
        进入对比行数=kept_rows,
        未匹配行数=max(raw_rows - kept_rows, 0),
        匹配率=round(kept_rows / raw_rows * 100, 1) if raw_rows else 0.0,
        深圳行数=shenzhen,
        其他行数=kept_rows - shenzhen,
        结果sheet数=len(result),
    )
    if stats:
        ctx.add_summary_group("各周期文件", stats)


# ---------------------------------------------------------------- 预检
def _item(
    path: Path,
    source: str,
    project: Path | None,
    shared_dirs: tuple[str, ...],
) -> dict[str, Any]:
    rows, estimated = estimate_rows(path)
    return file_item(
        path,
        source=source,
        origin=file_origin(path, project, shared_dirs, default="upload"),
        rows=rows,
        estimated=estimated,
    )


def _sources(
    relation_items: list[dict],
    sales_items: list[dict],
    profile: SalesProfile = DEFAULT_PROFILE,
) -> list[dict[str, Any]]:
    return [
        source_row(
            channel="上游人工表",
            name="关系表",
            patterns=[RELATION_PATTERN],
            sheet="关系表",
            latest=True,
            files=relation_items,
        ),
        source_row(
            channel=profile.channel,
            name=profile.label,
            patterns=[profile.pattern],
            sheet=profile.sheet,
            files=sales_items,
        ),
    ]


def preflight(
    inputs: dict[str, Any],
    shared_dirs: tuple[str, ...] = (),
    *,
    profile: SalesProfile = DEFAULT_PROFILE,
) -> dict[str, Any]:
    """只列目录 + 读 xlsx dimension / 数 csv 换行，不解析表格数据。"""
    warnings: list[str] = []
    raw_dir = inputs.get("input_dir")
    project = Path(str(raw_dir)) if raw_dir else None
    dir_ok = bool(project is not None and project.is_dir())
    checks: list[dict[str, Any]] = []

    relation: Path | None = None
    relation_ok = False
    relation_error = ""
    relation_candidates: list[Path] = []
    if not dir_ok:
        relation_error = f"数据文件夹不存在:{project or '(未选择)'}"
    else:
        relation_candidates = glob_any(project, (RELATION_PATTERN,))
        try:
            relation = pick_relation(project)
            relation_ok = True
        except ValueError as exc:
            relation_error = str(exc)

    sales: list[Path] = []
    sales_error = ""
    if not dir_ok:
        sales_error = f"数据文件夹不存在:{project or '(未选择)'}"
    else:
        sales = glob_any(project, (profile.pattern,))

    relation_items = [
        _item(path, SOURCE_RELATION, project, shared_dirs)
        for path in relation_candidates
        if path.is_file()
    ]
    sales_items = [_item(path, _sales_source(profile), project, shared_dirs) for path in sales]
    all_items = [*relation_items, *sales_items]

    # 输入目录检查
    checks.append(
        slot_check(
            "input_dir",
            ok=dir_ok,
            message=(
                f"数据文件夹已就绪 · 找到 {len(all_items)} 个相关文件" if dir_ok
                else relation_error
            ),
            matched_files=all_items,
            missing_patterns=[] if dir_ok else [RELATION_PATTERN, profile.pattern],
            missing_labels=[] if dir_ok else ["数据文件夹"],
        )
    )

    # 关系表检查；误选 relation_table-*.xlsx 只提示不拦运行
    legacy_selected = bool(relation is not None and relation.name.startswith("relation_table-"))
    legacy_message = "这个文件是「合表成关系表」的产物，不是销量对比要的人工关系表"
    if relation_ok and relation_items:
        rel_level = "warn" if legacy_selected else "ok"
        rel_message = legacy_message if legacy_selected else f"关系表: {relation.name}"
    else:
        rel_level = "error"
        rel_message = relation_error or f"{project} 下找不到匹配 {RELATION_PATTERN} 的文件"
    checks.append(
        slot_check(
            "relation_file",
            ok=relation_ok,
            level=rel_level,
            message=rel_message,
            matched_files=relation_items,
            missing_patterns=[] if relation_ok else [RELATION_PATTERN],
            missing_labels=[] if relation_ok else ["关系表"],
        )
    )

    # 销售文件检查；文件数不是 4 只提示（运行时由 build_comparison 校验周期数）
    if sales:
        sales_level = "warn" if len(sales) != 4 else "ok"
        sales_message = (
            f"找到 {len(sales)} 个{profile.label}文件"
            if len(sales) == 4
            else f"通常 4 个周期文件，实际 {len(sales)} 个；运行时要求恰好 4 个周期，可能失败"
        )
    else:
        sales_level = "error"
        sales_message = sales_error or f"{project} 下找不到匹配 {profile.pattern} 的文件"
    checks.append(
        slot_check(
            "sales_files",
            ok=bool(sales),
            level=sales_level,
            message=sales_message,
            matched_files=sales_items,
            missing_patterns=[] if sales else [profile.pattern],
            missing_labels=[] if sales else [f"{profile.label}文件"],
        )
    )

    # 警告顺序: 未匹配旧产物 → 周期数 → csv → xls
    if dir_ok:
        legacy_files = glob_any(project, (LEGACY_PATTERN,))
        if legacy_selected:
            append_warning(warnings, legacy_message)
        if legacy_files:
            append_warning(
                warnings,
                f"目录里有 {len(legacy_files)} 个 {LEGACY_PATTERN}（「合表成关系表」的产物），销量对比不会读取它们",
            )
    if sales and len(sales) != 4:
        append_warning(warnings, checks[-1]["message"])
    summary = summarize_items(all_items)
    if "csv" in summary["formats"]:
        append_warning(warnings, CSV_SHEET_WARNING)
    if "xls" in summary["formats"]:
        append_warning(warnings, XLS_ROWS_WARNING)

    sources = _sources(relation_items, sales_items, profile)
    ok = not any(check["level"] == "error" for check in checks)
    return report(
        ok=ok,
        checks=checks,
        sources=sources,
        warnings=warnings,
        file_count=summary["file_count"],
        estimated_rows=summary["estimated_rows"],
    )


