"""亚马逊物流库存导出：提取库龄列 -> 合计列 -> 过滤合计>0 -> 存「处理结果」文件。

用法:
    process_result.py            # 处理 D:\\Download 下全部原始导出文件
    process_result.py 评估       # 只评估处理结果文件能否合并（不做处理）
    process_result.py 8          # 8 进程并行处理

CLI 与网站共用本文件的核心逻辑：CLI 不传新参数时，默认的 SRC_DIR / 打印文案 /
并行语义与改造前逐字一致；网站侧（fba_inventory/pipeline.py）只传新增的可选参数
directory / out_dir / on_file，绝不读写 D:\\Download 常量。
"""

import glob
import os
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from maxtech_backend.tools.fba_inventory.constants import OUT_SUFFIX, PATTERN, SRC_DIR
from maxtech_backend.utils import log

ATTR_COLS = ["系统更新时间", "报告生成日期", "仓库", "站点", "SKU", "MSKU", "FNSKU"]
AGE_COLS = [
    "0~30天",
    "0~90天",
    "31~60天",
    "61~90天",
    "91~180天",
    "181~270天",
    "271~330天",
    "331~365天",
    "365天以上",
    "366~455天",
    "456天以上",
]
KEEP_COLS = ATTR_COLS + AGE_COLS + ["合计"]


def _as_dir(directory: str | Path | None) -> Path:
    """新参数为空时回到 CLI 的 SRC_DIR；这是默认值唯一的定义处。"""
    return Path(SRC_DIR) if directory is None else Path(directory)


def list_source_files(directory: str | Path | None = None) -> list[str]:
    """列出原始导出文件（已排除「处理结果」中间产物）。默认读 SRC_DIR。"""
    base = _as_dir(directory)
    files = sorted(glob.glob(os.path.join(str(base), PATTERN)))
    return [f for f in files if "处理结果" not in os.path.basename(f)]


def list_result_files(directory: str | Path | None = None) -> list[str]:
    """列出处理结果文件。默认读 SRC_DIR。"""
    base = _as_dir(directory)
    return sorted(glob.glob(os.path.join(str(base), "*处理结果.xlsx")))


def process_one(
    path: str | Path,
    out_dir: str | Path | None = None,
    on_file=None,
) -> tuple[int, int, float]:
    """处理单个导出文件，返回 (原始行数, 保留行数, 耗时秒)。

    out_dir 为空时写回 SRC_DIR（CLI 原行为）；网站侧传 ctx.output_dir。
    on_file 是可选回调 ``(name, rows_in, rows_kept, elapsed)``，在每个文件写完后调用；
    CLI 不传时这一行不会执行，打印文案与返回结构均不变。
    """
    t0 = time.time()
    df = pd.read_excel(path, engine="calamine")
    df = df[ATTR_COLS + AGE_COLS]
    for c in AGE_COLS:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    df["合计"] = df[AGE_COLS].sum(axis=1)
    out = df.loc[df["合计"] > 0, KEEP_COLS]

    stem = os.path.splitext(os.path.basename(path))[0]
    target_dir = _as_dir(out_dir)
    out_path = str(target_dir / (stem + OUT_SUFFIX))
    out.to_excel(out_path, engine="xlsxwriter", index=False, freeze_panes=(1, 0))
    elapsed = time.time() - t0
    name = os.path.basename(path)
    log.info(f"{name}: {len(df):,} 行 -> 保留 {len(out):,} 行 ({elapsed:.1f}s)")
    if on_file is not None:
        on_file(name, len(df), len(out), elapsed)
    return len(df), len(out), elapsed


def run_processing(
    parallel: int = 0,
    directory: str | Path | None = None,
    out_dir: str | Path | None = None,
    on_file=None,
) -> None:
    """批量处理；on_file 的签名是 (idx, total, name, rows_in, rows_kept, elapsed)。

    无新参数时走原来的分支与原来的 evaluate_merge()，CLI 行为不变。
    网站侧不使用本函数（逐文件取消与中间产物落盘需要更细的粒度），仅保留参数化
    以便将来复用；传了 directory / out_dir 时不再触碰 SRC_DIR 去评估合并。
    """
    files = list_source_files(directory)
    total_files = len(files)
    log.info(f"待处理文件数: {total_files}")
    t0 = time.time()
    if parallel > 1 and on_file is None:
        # 原 CLI 分支：函数与调用方式逐字保持
        from concurrent.futures import ProcessPoolExecutor

        with ProcessPoolExecutor(max_workers=parallel) as pool:
            stats = list(pool.map(_process_one_stats, files))
    elif parallel > 1:
        from concurrent.futures import ProcessPoolExecutor

        jobs = [(f, out_dir) for f in files]
        stats = []
        with ProcessPoolExecutor(max_workers=parallel) as pool:
            for idx, (path, item) in enumerate(
                zip(files, pool.map(_process_one_with_dir, jobs), strict=True), start=1
            ):
                stats.append(item)
                on_file(idx, total_files, os.path.basename(path), *item)
    else:
        stats = []
        for idx, path in enumerate(files, start=1):
            if on_file is None:
                stats.append(process_one(path, out_dir=out_dir))
            else:
                rows_in, rows_kept, elapsed = process_one(
                    path,
                    out_dir=out_dir,
                    on_file=lambda name, ri, ro, el, i=idx: on_file(
                        i, total_files, name, ri, ro, el
                    ),
                )
                stats.append((rows_in, rows_kept, elapsed))
    total_in = sum(s[0] for s in stats)
    total_out = sum(s[1] for s in stats)
    log.info(
        f"\n完成: 输入 {total_in:,} 行 -> 保留 {total_out:,} 行, 总耗时 {time.time() - t0:.1f}s"
    )
    if directory is None and out_dir is None:
        evaluate_merge()


def _process_one_stats(path: str) -> tuple[int, int, float]:
    return process_one(path)


def _process_one_with_dir(job: tuple[str, str | Path | None]) -> tuple[int, int, float]:
    """进程池入口：参数打包成可 pickle 的元组，避免把回调传进子进程。"""
    path, out_dir = job
    return process_one(path, out_dir=out_dir)


def evaluate_merge(directory: str | Path | None = None) -> None:
    """只评估处理结果文件能否合并（CLI 的「评估」子命令）。"""
    files = list_result_files(directory)
    if not files:
        log.info("未找到处理结果文件")
        return
    total_rows = 0
    log.info(f"\n处理结果文件数: {len(files)}")
    for f in files:
        wb = pd.read_excel(f, engine="calamine", header=None)
        rows, cols = wb.shape
        total_rows += max(rows - 1, 0)
        log.info(f"  {os.path.basename(f)}: {rows - 1:,} 行 x {cols} 列")
    merged = total_rows + 1
    log.info(f"\n合并后总行数(含 1 行表头): {merged:,} / Excel 上限 1,048,576")
    if merged <= 1_048_576:
        log.info("结论: ✅ 可合并到一个 sheet（103 列 -> 19 列后行数大幅缩减）")
    else:
        n_sheets = -(-merged // 1_048_576)
        log.info(f"结论: ❌ 超限，需拆 {n_sheets} 个 sheet 或用 CSV")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "评估":
        evaluate_merge()
    elif len(sys.argv) > 1 and sys.argv[1].isdigit():
        run_processing(parallel=int(sys.argv[1]))  # 例: process_result.py 8  -> 8 进程并行
    else:
        run_processing()
