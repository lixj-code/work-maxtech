"""C类产品的命令行入口: ``python -m tools.c_product -d "D:\\待整理\\7\\C类产品"``。"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

from maxtech_backend.tools.c_product.constants import INPUT_FOLDER, output_name
from maxtech_backend.tools.c_product.pipeline import build
from maxtech_backend.utils.excel import ExcelTool


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(
        prog="python -m tools.c_product",
        description="各站点库存表 → 分类含 C 的 MSKU 清单(站点 / 分类 / MSKU)",
    )
    parser.add_argument(
        "-d", "--dir", default=str(Path(r"D:\待整理\7") / INPUT_FOLDER), help="库存表文件夹"
    )
    parser.add_argument("-o", "--out", default="", help="产物路径, 默认写回输入文件夹")
    args = parser.parse_args(argv)

    folder = Path(args.dir)
    result, stats, missing, failed = build(folder)

    for info in stats:
        print(
            f"  [{info['站点']}] {info['文件']}: 读 {info['原始行数']:,} 行"
            f" → C类 {info['C类行数']:,} 行"
            f"(空 MSKU {info['空MSKU']})"
        )
    for line in failed:
        print(f"  [失败] {line}")
    for line in missing:
        print(f"  [跳过] {line}")

    out = Path(args.out) if args.out else folder / output_name()
    out.write_bytes(ExcelTool.write({"c类产品汇总": result}))
    print(f"产物: {out} · C类 {len(result):,} 行")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
