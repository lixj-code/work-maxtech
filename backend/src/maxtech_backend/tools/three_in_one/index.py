"""三合一表格汇总入口: 把 利润/销量/销额 三个 sheet 按 站点+SPU 合并求和。

运行方式(二选一,行为一致):
- ``python -m three_in_one``
- ``python three_in_one/index.py [--input-dir DIR] [--input FILE] [--output FILE]``
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from maxtech_backend.tools.three_in_one.constants import INPUT_PATTERN, OUTPUT_SUFFIX
from maxtech_backend.tools.three_in_one.core import RESULT_SHEET, merge_three_in_one
from maxtech_backend.tools.three_in_one.pipeline import pick_source
from maxtech_backend.utils import log
from maxtech_backend.utils.excel import ExcelTool

INPUT_DIR = Path("D:/待整理/7")  # 默认输入目录: 三合一文件放这里,结果也输出到这里


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m three_in_one",
        description="三合一汇总: 利润/销量/销额 三个 sheet 按 站点+SPU 合并求和",
    )
    parser.add_argument(
        "--input-dir", default=str(INPUT_DIR), help="源文件目录(默认 %(default)s)"
    )
    parser.add_argument(
        "--input",
        default=None,
        help=f"三合一文件;默认要求输入目录里恰好一份 {INPUT_PATTERN},多份必须指定",
    )
    parser.add_argument(
        "--output", default=None, help=f"输出文件;默认 <原文件名>{OUTPUT_SUFFIX}(同目录)"
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出警告和错误")
    return parser


def main(argv: list[str] | None = None) -> int:
    """装配输入输出并执行,返回进程退出码。"""
    args = build_parser().parse_args(argv)
    if args.quiet:
        log.set_level("WARNING")
    input_dir = Path(args.input_dir).expanduser()
    started = time.perf_counter()

    try:
        source = pick_source({"input_dir": str(input_dir), "source_file": args.input})
    except ValueError as exc:
        log.warn(f"三合一文件定位失败: {exc}")
        return 1
    log.info(f"输入: {source.name}")

    try:
        result = merge_three_in_one(source)
    except ValueError as exc:
        log.warn(f"处理失败: {exc}")
        return 1

    output = (
        Path(args.output).expanduser()
        if args.output
        else source.with_name(source.stem + OUTPUT_SUFFIX)
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(ExcelTool.write({RESULT_SHEET: result}))
    log.info(f"输出: {output}")
    log.info(f"结果: {result.shape[0]} 行 x {result.shape[1]} 列, sheet [{RESULT_SHEET}]")
    log.info(f"耗时: {time.perf_counter() - started:.1f} 秒")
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
