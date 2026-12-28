"""库存表汇总的命令行入口: ``python -m tools.inventory_summary -d D:\\待整理\\7\\库存表汇总``。"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

from maxtech_backend.tools.inventory_summary.constants import (
    EXCLUDE_OPERATORS,
    INPUT_FOLDER,
    output_name,
    parse_operators,
)
from maxtech_backend.tools.inventory_summary.pipeline import build_report


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(
        prog="python -m tools.inventory_summary", description="把各站点库存表汇总成一份 xlsx"
    )
    parser.add_argument(
        "-d", "--dir", default=str(Path(r"D:\待整理\7") / INPUT_FOLDER), help="库存表所在文件夹"
    )
    parser.add_argument("-o", "--out", default="", help="产物路径, 默认写回输入文件夹")
    parser.add_argument(
        "--exclude",
        default=",".join(EXCLUDE_OPERATORS),
        help="排除的运营, 逗号分隔; 传空字符串表示谁都不排除",
    )
    args = parser.parse_args(argv)

    folder = Path(args.dir)
    out_path = Path(args.out) if args.out else folder / output_name()
    result, writer, tables = build_report(
        folder, out_path, exclude_operators=parse_operators(args.exclude)
    )

    print(f"产物: {result}")
    for site, rows in sorted(writer.row_counts.items()):
        print(f"  {site}: {rows:,} 行")
    total = sum(table.row_count for table in tables)
    skipped = sum(table.skipped_operator for table in tables)
    print(f"合计: {total:,} 行; 排除运营 {skipped:,} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
