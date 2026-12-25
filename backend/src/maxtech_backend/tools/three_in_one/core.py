"""三合一表格汇总: 把 利润/销量/销额 三张 sheet 合并后按 站点+SPU 求和。

由 backend 项目 ``services/three_in_one.py`` 迁移而来,业务规则保持一致。
纯函数: 不打印日志、不写文件,输入输出都交给调用方(index.py)。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from maxtech_backend.utils.excel import ExcelTool, SheetSource

SHEET_NAMES: tuple[str, ...] = ("利润", "销量", "销额")  # 参与汇总的 sheet
GROUP_COLS: tuple[str, ...] = ("站点", "SPU")  # 分组键
DATA_START = 7  # 数据列起点:表头第 8 列(下标 7)起全部视为数据列
HEADER_SHEET = SHEET_NAMES[0]  # 以第一个 sheet 的表头定义列结构
ABS_SHEET = SHEET_NAMES[0]  # 只有该 sheet 的数据列取绝对值
RESULT_SHEET = "站点SPU汇总"  # 输出 excel 的 sheet 名


def _read_sheet_in_thread(source: SheetSource, name: str) -> tuple[str, pd.DataFrame]:
    """单张表单独开一个工作簿读: pandas 的 ExcelFile 不是线程安全的, 各读各的。"""
    with ExcelTool(source) as book:
        return name, book.read_sheet(name)


def merge_three_in_one(source: SheetSource) -> pd.DataFrame:
    """汇总三合一表格,返回按 ``站点`` + ``SPU`` 求和、且按合计降序的结果表。

    :raises ValueError: 缺少必需的 sheet、分组列,或数据列时
    """
    with ExcelTool(source) as book:
        sheet_names = book.sheet_names()
    missing_sheets = [name for name in SHEET_NAMES if name not in sheet_names]
    if missing_sheets:
        raise ValueError(f"三合一文件缺少 sheet:{missing_sheets},实际包含 {sheet_names}")

    # 三张表互不依赖, 并行读(calamine 读取期间释放 GIL): 202MB 实测 46.7s → 34.2s
    with ThreadPoolExecutor(max_workers=len(SHEET_NAMES)) as pool:
        futures = {
            name: pool.submit(_read_sheet_in_thread, source, name) for name in SHEET_NAMES
        }
        frames = {name: future.result()[1] for name, future in futures.items()}

    # 表头 sheet 同时决定列结构并参与汇总, 避免重复解析大文件
    first = frames[HEADER_SHEET]

    missing_cols = [col for col in GROUP_COLS if col not in first.columns]
    if missing_cols:
        raise ValueError(f"表 {HEADER_SHEET} 缺少分组列:{missing_cols}")

    data_cols = list(first.columns[DATA_START:])
    if not data_cols:
        raise ValueError(f"表 {HEADER_SHEET} 第 {DATA_START + 1} 列起没有数据列")

    keep_cols = [*GROUP_COLS, *data_cols]

    parts: list[pd.DataFrame] = []
    for name in SHEET_NAMES:
        # 按 keep_cols 选列:某张表缺列会直接报错,不会静默丢列算出错结果
        raw = frames[name]
        part = ExcelTool.select_columns(raw, keep_cols, sheet=name)
        part = part[keep_cols].copy()  # copy:下面要按列赋值,不污染上面解析出来的原表
        if name == ABS_SHEET:
            part[data_cols] = part[data_cols].abs()
        parts.append(part)

    merged = pd.concat(parts, ignore_index=True)

    # total 只是排序键,排完就丢掉,不进最终结果
    return (
        merged.groupby(list(GROUP_COLS), as_index=False)[data_cols]
        .sum()
        .assign(total=lambda frame: frame[data_cols].sum(axis=1))
        .sort_values("total", ascending=False)
        .drop(columns="total")
        .reset_index(drop=True)
    )
