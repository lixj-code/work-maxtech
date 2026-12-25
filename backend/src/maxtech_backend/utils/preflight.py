"""预检报告的统一组装。

四个工具的 ``preflight()`` 只需要回答三件事: 查哪些文件、怎么估行数、给什么提示;
报告本身的字段、层级与口径全部收在这里, 保证 web 层拿到的结构永远一致
(结构定义见 ``docs/web/架构与服务.md``)。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from maxtech_backend.utils.files import estimate_rows

XLS_ROWS_WARNING = (
    "xls 单表上限 65,536 行，超限数据会被 Excel 拆成多张 sheet，工具只读指定的那一张"
)
CSV_SHEET_WARNING = "csv 只会读入唯一一张工作表，请求的 sheet 名不生效"


def file_item_from_path(
    path: Path, *, source: str, origin: str = "project"
) -> dict[str, Any]:
    """「一个输入文件一行」的标准写法: 估行数 + 组装文件项。

    各工具原先各写一遍同样的三行(``estimate_rows`` + ``file_item``); 估不到行数的
    格式(xls)保留 ``None``, 页面显示"规模未知", 与该函数引入前一致。
    """
    rows, estimated = estimate_rows(path)
    return file_item(path, source=source, origin=origin, rows=rows, estimated=estimated)


def append_warning(warnings: list[str], text: str) -> None:
    """预检警告去重追加: 同一句话只保留一次, 空串忽略。"""
    text = str(text).strip()
    if text and text not in warnings:
        warnings.append(text)


def file_item(
    path: Path,
    *,
    source: str,
    origin: str,
    rows: int | None = None,
    estimated: bool = False,
) -> dict[str, Any]:
    """匹配到的文件在「数据准备」页占一行。"""
    try:
        size = path.stat().st_size
    except OSError:  # 文件在枚举与读取之间被删/被占用, 当成 0 字节继续渲染
        size = 0
    return {
        "name": path.name,
        "path": str(path),
        "size_bytes": size,
        "estimated_rows": rows,
        "estimated": estimated,
        "source": source,
        "format": path.suffix.lower().lstrip("."),
        "origin": origin,
    }


def file_origin(
    path: Path,
    project: Path | None,
    shared_dirs: Sequence[str | Path] = (),
    *,
    default: str = "project",
) -> str:
    """文件从哪来: ``shared``(公用库) / ``project``(项目文件夹) / 其余交给 ``default``。

    销量对比的默认值是 ``upload``(文件可能是上传暂存后挂进来的), 其余工具默认 ``project``。
    """
    for raw in shared_dirs:
        shared = Path(raw)
        if not shared.is_dir():
            continue
        try:
            path.resolve().relative_to(shared.resolve())
        except ValueError:
            continue
        return "shared"
    if project is not None and path.parent == project:
        return "project"
    return default


def slot_check(
    slot_id: str,
    *,
    ok: bool,
    message: str,
    matched_files: Sequence[dict[str, Any]] = (),
    missing_patterns: Sequence[str] = (),
    missing_labels: Sequence[str] = (),
    level: str | None = None,
) -> dict[str, Any]:
    """一条检查项。``level`` 不传时按 ``ok`` 推导(ok / error)。"""
    return {
        "slot_id": slot_id,
        "ok": bool(ok),
        "level": level or ("ok" if ok else "error"),
        "message": message,
        "matched_files": list(matched_files),
        "missing_patterns": list(missing_patterns),
        "missing_labels": list(missing_labels),
    }


def source_row(
    *,
    channel: str,
    name: str,
    patterns: Sequence[str] = (),
    sheet: str = "",
    latest: bool = False,
    files: Sequence[dict[str, Any]] = (),
) -> dict[str, Any]:
    """一类数据来源在「数据准备」页占一行``status``/``file_count`` 由文件清单推导。"""
    items = list(files)
    return {
        "channel": channel,
        "name": name,
        "patterns": list(patterns),
        "sheet": sheet,
        "latest": bool(latest),
        "files": items,
        "status": "ok" if items else "missing",
        "file_count": len(items),
    }


def summarize_items(items: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """汇总文件清单: 已知行数合计 / 规模未知的文件数 / 出现过的格式。

    ``estimated_rows`` 在没有任何已知行数时为 ``None``(页面显示"规模未知"),
    全部为 0 也为 ``None`` —— 与改造前各工具的口径保持一致。
    """
    listed = list(items)
    known = [
        int(item["estimated_rows"])
        for item in listed
        if item.get("estimated_rows") is not None
    ]
    formats = {str(item.get("format") or "") for item in listed}
    return {
        "file_count": len(listed),
        "estimated_rows": sum(known) or None,
        "unknown": len(listed) - len(known),
        "formats": formats - {""},
    }


def report(
    *,
    ok: bool,
    checks: Sequence[dict[str, Any]],
    sources: Sequence[dict[str, Any]],
    warnings: Sequence[str] = (),
    file_count: int | None = None,
    estimated_rows: int | None = None,
) -> dict[str, Any]:
    """预检报告外壳。``file_count`` 不传时按各来源文件的并集大小推导。

    ``file_count`` 单独开放是因为三合一是单文件工具: 三个 sheet 各占一行来源清单,
    但文件数只能是 1。
    """
    rows = list(sources)
    total_files = (
        file_count
        if file_count is not None
        else sum(int(row["file_count"]) for row in rows)
    )
    return {
        "ok": bool(ok),
        "checks": list(checks),
        "sources": rows,
        "ready_count": sum(1 for row in rows if row["status"] == "ok"),
        "source_count": len(rows),
        "warnings": list(warnings),
        "estimate": {
            "file_count": total_files,
            "estimated_rows": estimated_rows,
            "last_elapsed_sec": None,
        },
    }
