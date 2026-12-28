"""三合一汇总的编排层: 把 core.py 的纯函数接到任务契约上。

CLI 入口 three_in_one/index.py 保持不变,两套共用同一批业务函数。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from maxtech_backend.tools.three_in_one.constants import INPUT_PATTERN, OUTPUT_SUFFIX
from maxtech_backend.tools.three_in_one.core import RESULT_SHEET, SHEET_NAMES, merge_three_in_one
from maxtech_backend.utils.excel import ExcelTool
from maxtech_backend.utils.files import glob_any, is_within
from maxtech_backend.utils.preflight import (
    XLS_ROWS_WARNING,
    file_item,
    report,
    slot_check,
    source_row,
)


def _input_dir(inputs: dict[str, Any]) -> Path | None:
    raw = inputs.get("input_dir")
    return Path(str(raw)).expanduser() if raw else None


def _explicit_file(inputs: dict[str, Any], directory: Path | None) -> Path | None:
    raw = inputs.get("source_file")
    if not raw:
        return None
    path = Path(str(raw)).expanduser()
    if not path.is_absolute() and directory is not None:
        path = directory / path  # 只给文件名时按输入目录解析
    return path


def _candidates(inputs: dict[str, Any]) -> list[Path]:
    """预检展示用: 指定了就列它,没指定就列目录里全部匹配文件。"""
    directory = _input_dir(inputs)
    explicit = _explicit_file(inputs, directory)
    if explicit is not None:
        return [explicit]
    if directory is None or not directory.is_dir():
        return []
    return glob_any(directory, (INPUT_PATTERN,))


def pick_source(inputs: dict[str, Any]) -> Path:
    """定位三合一文件: 只读输入目录,多份就要求指定,不按修改时间猜。

    :raises ValueError: 目录/文件不存在,没有匹配,多份未指定,或指定的文件在目录外
    """
    directory = _input_dir(inputs)
    explicit = _explicit_file(inputs, directory)
    if explicit is not None:
        if not explicit.is_file():
            raise ValueError(f"三合一文件不存在:{explicit}")
        base = directory or explicit.parent
        if not base.is_dir():
            raise ValueError(f"文件夹不存在:{base}")
        if not is_within(explicit, base):
            raise ValueError(
                f"三合一文件必须放在输入目录里:{base}\n实际选中 {explicit}\n"
                "工具只读输入目录, 不从别的目录取数"
            )
        return explicit
    if directory is None:
        raise ValueError("请先选择三合一文件,或它所在的文件夹")
    if not directory.is_dir():
        raise ValueError(f"文件夹不存在:{directory}")
    candidates = glob_any(directory, (INPUT_PATTERN,))
    if not candidates:
        raise ValueError(f"{directory} 下找不到匹配 {INPUT_PATTERN} 的文件")
    if len(candidates) > 1:
        names = "\n".join(f"  - {path.name}" for path in candidates)
        raise ValueError(
            f"输入目录里有 {len(candidates)} 份三合一文件, 请在「三合一文件」槽位指定一份"
            f"(不按修改时间自动挑选):\n{names}"
        )
    return candidates[0]


def run(ctx: Any) -> None:
    read = ctx.stage("read")
    source = pick_source(ctx.inputs)
    read.detail(f"打开 {source.name}")
    with ExcelTool(source) as book:
        sheets = book.sheet_names()
    missing = [name for name in SHEET_NAMES if name not in sheets]
    if missing:
        raise ValueError(f"三合一文件缺少 sheet:{missing},实际包含 {sheets}")
    read.done(f"{source.name} · 三张工作表齐全")

    merge = ctx.stage("merge")
    merge.detail("三个工作表按「站点+SPU」加总")
    result = merge_three_in_one(source)
    ctx.log(f"汇总完成: {result.shape[0]:,} 行 × {result.shape[1]} 列")
    merge.done(f"{result.shape[0]:,} 行")

    write = ctx.stage("write")
    filename = source.stem + OUTPUT_SUFFIX
    ctx.write_artifact(
        {RESULT_SHEET: result},
        filename=filename,
        description=f"按「站点+SPU」加总,工作表 {RESULT_SHEET}",
    )
    write.done(filename)

    unique_sites = result["站点"].nunique() if "站点" in result.columns else 0
    unique_spu = result["SPU"].nunique() if "SPU" in result.columns else 0
    ctx.set_summary(
        结果行数=int(result.shape[0]),
        结果列数=int(result.shape[1]),
        站点数=int(unique_sites),
        SPU数=int(unique_spu),
    )


def _source_rows(files: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """就绪清单: 三合一是单文件工具,三张工作表各占一行(共用同一个文件)。"""
    return [
        source_row(
            channel="三合一工作簿",
            name=name,
            patterns=[INPUT_PATTERN],
            sheet=name,
            latest=False,
            files=files,
        )
        for name in SHEET_NAMES
    ]


def preflight(inputs: dict[str, Any], shared_dirs: tuple[str, ...] = ()) -> dict[str, Any]:
    """只读工作表名,不解析数据(百毫秒级)。三合一是单文件工具,不用公用库。"""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    try:
        source = pick_source(inputs)
    except ValueError as exc:
        items = [
            file_item(path, source="三合一文件", origin="project")
            for path in _candidates(inputs)
            if path.is_file()
        ]
        return report(
            ok=False,
            checks=[
                slot_check(
                    "input_dir",
                    ok=False,
                    message=str(exc),
                    matched_files=items,
                    missing_patterns=[] if items else [INPUT_PATTERN],
                    missing_labels=[] if items else ["三合一文件"],
                )
            ],
            sources=_source_rows([]),
            file_count=len(items),
        )

    source_item = file_item(source, source="三合一文件", origin="project")

    try:
        with ExcelTool(source) as book:
            sheets = book.sheet_names()
    except Exception as exc:  # noqa: BLE001 - 预检要转成人话,不能让异常冒到 HTTP 层
        return report(
            ok=False,
            checks=[
                slot_check(
                    "input_dir",
                    ok=False,
                    message=f"打不开这个文件:{exc}",
                    matched_files=[source_item],
                )
            ],
            sources=_source_rows([source_item]),
            file_count=1,
        )

    missing = [name for name in SHEET_NAMES if name not in sheets]
    if source.suffix.lower() == ".csv":
        missing = list(SHEET_NAMES)
        message = "三合一需要「利润 / 销量 / 销额」三张工作表,csv 只有一张表,请改用 xlsx 或 xls"
    elif missing:
        message = f"缺少工作表:{'、'.join(missing)};实际包含 {'、'.join(sheets)}"
    else:
        message = f"工作表齐全:{'、'.join(SHEET_NAMES)}"

    checks.append(
        slot_check(
            "input_dir",
            ok=not missing,
            message=message,
            matched_files=[source_item],
            missing_labels=missing,
        )
    )
    if not missing and source.suffix.lower() == ".xls":
        warnings.append(XLS_ROWS_WARNING)

    return report(
        ok=not missing,
        checks=checks,
        sources=_source_rows([source_item]),
        warnings=warnings,
        file_count=1,
    )
