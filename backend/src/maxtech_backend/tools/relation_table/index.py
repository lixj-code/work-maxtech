"""relation_table 入口: 文件分类读取 → 分组清洗去重 → MSKU 汇总,每个分组一张 sheet。

第一张 MSKU汇总(店铺&MSKU 站点&MSKU + 8 个数据列),之后是各分组明细(来源 + 8 个数据列)。

运行方式(二选一,行为一致):
- ``python -m relation_table``
- ``python relation_table/index.py [--input-dir DIR] [--output FILE] [--date YYYY.MM.DD]``
"""

from __future__ import annotations

import argparse
import datetime
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from maxtech_backend.tools.relation_table.constants import OUTPUT_PREFIX, SUMMARY_SHEET
from maxtech_backend.tools.relation_table.detail import build_detail
from maxtech_backend.tools.relation_table.loaders import load, locate
from maxtech_backend.tools.relation_table.summary import build_summary
from maxtech_backend.utils import log
from maxtech_backend.utils.excel import ExcelTool

INPUT_DIR = Path("D:/待整理/7")  # 默认输入目录: 源文件都放这里,结果也输出到这里


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m relation_table",
        description="合表成关系表: 各来源明细按分组出 sheet → MSKU汇总(组合键 + 8 个数据列)",
    )
    parser.add_argument("--input-dir", default=str(INPUT_DIR), help="源文件目录(默认 %(default)s)")
    parser.add_argument(
        "--output",
        default=None,
        help=f"输出文件;默认 <input-dir>/{OUTPUT_PREFIX}-<日期>.xlsx",
    )
    parser.add_argument("--date", default=None, help="输出文件名里的日期 YYYY.MM.DD(默认今天)")
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出警告和错误")
    return parser


def main(argv: list[str] | None = None) -> int:
    """装配输入输出并执行,返回进程退出码。"""
    args = build_parser().parse_args(argv)
    if args.quiet:
        log.set_level("WARNING")
    input_dir = Path(args.input_dir).expanduser()
    started = time.perf_counter()

    found = locate(input_dir)
    log.info("输入文件:")
    for source, files in found:
        detail = (
            files[0].name
            if len(files) == 1
            else f"{len(files)} 个: {', '.join(p.name for p in files)}"
        )
        log.info(f"  [{source.channel}/{source.name}] {detail}")

    try:
        groups = load(found)
    except ValueError as exc:
        log.warn(f"处理失败: {exc}")
        return 1

    summary, stats = build_summary(pd.concat(list(groups.values()), ignore_index=True))
    log.info(f"\n{SUMMARY_SHEET}:")
    log.info(stats)

    if args.output:
        output = Path(args.output).expanduser()
    else:
        day = args.date or datetime.date.today().strftime("%Y.%m.%d")
        output = input_dir / f"{OUTPUT_PREFIX}-{day}.xlsx"
    output.parent.mkdir(parents=True, exist_ok=True)
    sheets: dict[str, pd.DataFrame] = {SUMMARY_SHEET: summary}
    sheets.update({name: build_detail(frame) for name, frame in groups.items()})
    output.write_bytes(ExcelTool.write(sheets))

    log.info(f"\n输出: {output}")
    for name, frame in sheets.items():
        log.info(f"  [{name}] {frame.shape[0]} 行 x {frame.shape[1]} 列")
    log.info(f"总耗时: {time.perf_counter() - started:.1f} 秒")
    return 0


def cli(argv: list[str] | None = None) -> int:
    """命令行入口: 把 FileNotFoundError 变成可读提示 + 退出码 1。"""
    try:
        return main(argv)
    except FileNotFoundError as exc:
        log.warn(f"找不到输入文件: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(cli())
