"""运营表的命令行入口: ``python -m tools.operation_table -d D:\\待整理\\7\\运营表``。"""

from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path

from maxtech_backend.tools.operation_table.constants import INPUT_FOLDER, output_name
from maxtech_backend.tools.operation_table.pipeline import build
from maxtech_backend.utils.excel import ExcelTool


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(
        prog="python -m tools.operation_table",
        description="按来源取列, 出 产品成本 / 产品重量 / Listing 三张表",
    )
    parser.add_argument(
        "-d", "--dir", default=str(Path(r"D:\待整理\7") / INPUT_FOLDER), help="运营表文件夹"
    )
    parser.add_argument("-o", "--out", default="", help="产物路径, 默认写回输入文件夹")
    args = parser.parse_args(argv)

    folder = Path(args.dir)
    sheets, stats, missing = build(folder)
    out = Path(args.out) if args.out else folder / output_name()
    out.write_bytes(ExcelTool.write(sheets))

    for info in stats:
        print(
            f"  [{info['来源']}] {info['文件']}: 读 {info['原始行数']:,} 行"
            f" → {info['结果行数']:,} 行"
            f"(空值 {info['空值跳过']} · 非数值 {info['非数值']} · 重复 {info['重复']})"
        )
        if info["冲突"]:
            print(f"    取值不一致(保留第一条): {'、'.join(info['冲突'])}")
    for line in missing:
        print(f"  [跳过] {line}")
    print(f"产物: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
