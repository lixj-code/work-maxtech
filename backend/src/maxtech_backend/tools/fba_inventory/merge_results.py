"""把「处理结果」xlsx 合并为一个 xlsx，按文件整块分 N 个 sheet。

用法: merge_results.py [并行进程数，默认 8]

CLI 与网站共用本文件的核心逻辑：CLI 的 main() 只负责取默认目录/输出路径，
核心 merge() 接受任意文件列表与输出路径；网站侧只合并本次 extract 生成的文件，
不扫全目录，避免混入历史批次。constant_memory=True 与分片口径均未改动。
"""

import glob
import os
import re
import sys
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path

import pandas as pd
import xlsxwriter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from maxtech_backend.tools.fba_inventory.constants import MERGED_NAME, SRC_DIR
from maxtech_backend.utils import log

OUT_PATH = os.path.join(SRC_DIR, MERGED_NAME)
SHEET_ROW_LIMIT = 1_048_575  # 每 sheet 数据行上限（留表头）


def list_result_files(directory: str | None = None) -> list[str]:
    """CLI 默认扫 SRC_DIR；网站侧不调用这个函数。"""
    base = SRC_DIR if directory is None else str(directory)
    files = sorted(glob.glob(os.path.join(base, "*处理结果.xlsx")))
    return [f for f in files if not os.path.basename(f).startswith("~$")]  # 跳过 Excel 锁定临时文件


def row_count_via_zip(path: str) -> int:
    """秒级取行数：解析 sheet XML dimension（xlsxwriter 写出的 dimension 准确）。"""
    z = zipfile.ZipFile(path)
    try:
        sn = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml", n))[0]
        head = z.open(sn).read(4096).decode("utf-8", "ignore")
        m = re.search(r'<dimension ref="A1:([A-Z]+)(\d+)"', head)
        return int(m.group(2)) - 1 if m else 0
    finally:
        z.close()


def read_one(path: str):
    """子进程读取单个结果文件，返回 (绝对路径, 列名, 行数据列表)。

    返回绝对路径是为了让网站侧传入任意目录下的中间产物时，sheet_of 仍能按
    group_files 里同一把 key 找到对应 sheet；CLI 打印时用 basename，输出不变。
    """
    df = pd.read_excel(path, engine="calamine")
    df = df.astype(object).where(df.notna(), None)  # 数值列 NaN 必须先转 object 才能替换成 None
    return os.path.abspath(str(path)), list(df.columns), list(df.itertuples(index=False, name=None))


def group_files(files, counts):
    """按文件整块贪心分组，组数尽量少且每组不超过 SHEET_ROW_LIMIT。"""
    groups, cur, cur_n = [], [], 0
    for f, n in zip(files, counts, strict=True):
        if cur and cur_n + n > SHEET_ROW_LIMIT:
            groups.append(cur)
            cur, cur_n = [], 0
        cur.append(f)
        cur_n += n
    if cur:
        groups.append(cur)
    return groups


def merge(files, out_path, workers: int = 8, on_file=None, parallel: bool = True) -> None:
    """把 files 合并到 out_path；on_file 可选，签名 (idx, total, name, rows)。

    files 可以是任意目录下的路径列表（网站侧只传本次运行产出的文件）。
    out_path 通常是 <final>.partial，由调用方走 ctx.write_artifact 原子改名。

    ``parallel=True``（CLI 默认）走原来的进程池；``parallel=False`` 用于网站侧：
    worker 本身是 daemon 进程，不允许再 spawn 子进程（设计 D8 的顺序处理），
    此时直接在当前进程逐个 read_one。两条分支只切换读取迭代器，写 sheet 的
    循环体完全共用，合并口径与列序不受影响。
    """
    t0 = time.time()
    files = [os.path.abspath(str(f)) for f in files]
    total_files = len(files)
    log.info(f"结果文件数: {total_files}")

    counts = [row_count_via_zip(f) for f in files]
    total = sum(counts)
    groups = group_files(files, counts)
    log.info(
        f"总数据行: {total:,} -> 拆 {len(groups)} 个 sheet，各组行数: "
        + ", ".join(
            f"{sum(c for f, c in zip(files, counts, strict=True) if f in g):,}" for g in groups
        )
    )

    wb = xlsxwriter.Workbook(str(out_path), {"constant_memory": True})
    hdr_fmt = wb.add_format({"bold": True, "bg_color": "#D9E1F2", "border": 1})
    sheets = [wb.add_worksheet(f"Sheet{i + 1}") for i in range(len(groups))]
    sheet_of = {}
    for gi, g in enumerate(groups):
        for f in g:
            sheet_of[f] = sheets[gi]
    row_of = {id(ws): 0 for ws in sheets}

    header_written = set()
    if parallel:
        # CLI 原路径：仍用进程池，workers 含义与输出逐字不变
        pool_ctx = ProcessPoolExecutor(max_workers=min(int(workers), total_files))
        results_iter = lambda pool: pool.map(read_one, files, chunksize=1)  # noqa: E731
    else:
        # 网站侧：根本不建池（workers=1 也仍会 spawn，不能只调小并发数）
        pool_ctx = nullcontext(None)
        results_iter = lambda _pool: (read_one(f) for f in files)  # noqa: E731
    with pool_ctx as pool:
        for idx, (fname, cols, rows) in enumerate(results_iter(pool), start=1):
            ws = sheet_of[fname]
            r0 = row_of[id(ws)]
            if id(ws) not in header_written:
                ws.write_row(0, 0, cols, hdr_fmt)
                header_written.add(id(ws))
                r0 = 1
            for i, row in enumerate(rows):
                ws.write_row(r0 + i, 0, row)
            row_of[id(ws)] = r0 + len(rows)
            log.info(f"  {os.path.basename(fname)}: {len(rows):,} 行 -> {ws.get_name()}")
            if on_file is not None:
                on_file(idx, total_files, os.path.basename(fname), len(rows))

    wb.close()
    log.info(f"\n完成: {out_path}, 总耗时 {time.time() - t0:.1f}s")
    log.info(f"各 sheet 行数: {[row_of[id(ws)] for ws in sheets]}")


def main() -> None:
    """CLI 薄壳：默认目录 + 默认输出路径 + 可选并行数。"""
    workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    merge(list_result_files(), OUT_PATH, workers=workers)


if __name__ == "__main__":
    main()
