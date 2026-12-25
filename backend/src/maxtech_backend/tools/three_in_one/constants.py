"""三合一汇总的文件命名: CLI 与网站编排共用。"""

from __future__ import annotations

INPUT_PATTERN = "三合一-*.xlsx"  # 取修改时间最新的一个
OUTPUT_SUFFIX = "-合并结果.xlsx"  # 输出文件名 = 原文件名 + 此后缀
