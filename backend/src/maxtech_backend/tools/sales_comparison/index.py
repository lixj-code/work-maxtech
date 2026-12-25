"""销量对比入口: 读「关系表-*」+ 销售明细(积加「销售表现」或领星「产品表现」),自动清洗并输出 4 周期对比结果。

运行方式(二选一,行为一致):
- ``python -m sales_comparison [--source jijia|lingxing]``
- ``python sales_comparison/index.py [--input-dir DIR] [--relation FILE] [--sales FILE...] [--output FILE] [--dump FILE|-]``

``--source`` 默认 jijia(销售表现, ``*销售表现*MSKU*.xlsx`` / sheet「按月导出」);
``--source lingxing`` 读 ``产品表现*MSKU*.xlsx`` / sheet1, 并把订单毛利/广告符号/站点代码归一到同一口径。

周期基准由数据本身决定(不是系统时间),所以这里没有 ``--date``。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # 允许 python xxx.py 直接跑

from maxtech_backend.tools.sales_comparison.adapters import (
    DEFAULT_PROFILE,
    PROFILES,
    SalesFrameReader,
    relation_from_excel,
)
from maxtech_backend.tools.sales_comparison.constants import (
    DUMP_NAME,
    RELATION_PATTERN,
    RESULT_NAME,
)
from maxtech_backend.tools.sales_comparison.pipeline import pick_relation
from maxtech_backend.tools.sales_comparison.processor import compare
from maxtech_backend.utils import log
from maxtech_backend.utils.excel import ExcelTool

INPUT_DIR = Path("D:/待整理/7")  # 默认输入目录: 关系表与销售文件都放这里,结果也输出到这里
DUMP_MATCHED = True  # True 时额外输出匹配明细,便于人工核对


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m sales_comparison",
        description="销量对比: 关系表 + 销售明细(销售表现/产品表现) → 环比/同比 4 周期对比",
    )
    parser.add_argument(
        "--source",
        choices=tuple(PROFILES),
        default=DEFAULT_PROFILE.key,
        help="数据源: jijia=销售表现(默认), lingxing=产品表现",
    )
    parser.add_argument(
        "--input-dir", default=str(INPUT_DIR), help="源文件目录(默认 %(default)s)"
    )
    parser.add_argument(
        "--relation",
        default=None,
        help=f"关系表;默认要求输入目录里恰好一份 {RELATION_PATTERN},多份必须指定",
    )
    parser.add_argument(
        "--sales", nargs="+", default=None, help="销售文件(可多个);默认取目录下全部匹配文件"
    )
    parser.add_argument("--output", default=None, help=f"结果文件;默认 <input-dir>/{RESULT_NAME}")
    parser.add_argument(
        "--dump",
        default=None,
        help=f"匹配明细文件;默认 <input-dir>/{DUMP_NAME},传 - 关闭",
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出警告和错误")
    return parser


def main(argv: list[str] | None = None) -> int:
    """装配输入输出并执行,返回进程退出码。"""
    args = build_parser().parse_args(argv)
    if args.quiet:
        log.set_level("WARNING")
    profile = PROFILES[args.source]
    input_dir = Path(args.input_dir).expanduser()
    started = time.perf_counter()

    try:
        relation = pick_relation(input_dir, args.relation)
    except ValueError as exc:
        log.warn(f"关系表定位失败: {exc}")
        return 1
    if args.sales:
        sales_files = [Path(item).expanduser() for item in args.sales]
    else:
        sales_files = sorted(input_dir.glob(profile.pattern))
    if not sales_files:
        log.warn(f"{input_dir} 下找不到匹配 {profile.pattern} 的文件")
        return 1

    log.info(f"关系表: {relation.name}")
    log.info(f"{profile.label}文件 ({len(sales_files)} 个):")
    for path in sales_files:
        log.info(f"  - {path.name}")

    try:
        reader = SalesFrameReader(sales_files, profile=profile)
        try:
            relation_df = relation_from_excel(relation)
        except BaseException:
            reader.cancel()
            raise
        rows, matched = reader.load(relation_df, want_dump=DUMP_MATCHED)
        result = compare(rows)
    except ValueError as exc:
        log.warn(f"处理失败: {exc}")
        return 1

    output = Path(args.output).expanduser() if args.output else input_dir / RESULT_NAME
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(ExcelTool.write(result))
    log.info(f"输出: {output}")
    for name, frame in result.items():
        log.info(f"  sheet [{name}]: {frame.shape[0]} 行 x {frame.shape[1]} 列")

    if DUMP_MATCHED and matched is not None and args.dump != "-":
        dump_output = Path(args.dump).expanduser() if args.dump else input_dir / DUMP_NAME
        dump_output.parent.mkdir(parents=True, exist_ok=True)
        dump_output.write_bytes(ExcelTool.write({"匹配明细": matched}))
        log.info(f"匹配明细: {dump_output}")
        log.info(f"  匹配明细: {matched.shape[0]} 行 x {matched.shape[1]} 列")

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

