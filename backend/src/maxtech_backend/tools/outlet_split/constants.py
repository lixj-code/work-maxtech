"""奥特莱推荐-拆表 · 口径定义(拆哪一列、留哪些列、文件怎么命名)。

口径来源: 用户 2026-12-09 的要求 ——
输入 `奥特莱推荐--2026.12.08.xlsx`(人工算完的结果表), 按 `Sheet1` 的 AG 列「分组」拆成多个文件,
每个文件只要 A-AF 列、只留计算结果不留公式, 但保留原表颜色;
文件名形如 `奥特莱推荐-US-2026.12.08 - 昆明.xlsx`(国家取自分组, 日期取源文件名)。
"""

from __future__ import annotations

import re

# 输入: 人工算完的结果表; 上游「奥特莱推荐」的统一字段产物也在同一目录, 靠 EXCLUDE_KEYWORDS 排除
PATTERN = "奥特莱推荐*.xlsx"
EXCLUDE_KEYWORDS: tuple[str, ...] = ("统一字段",)

SHEET_NAME = "Sheet1"  # 只拆这一张表
GROUP_HEADER = "分组"  # 拆分依据的表头文字(AG 列)
# 表头里找不到「分组」时的兜底列号(1 起): AG = 33
FALLBACK_GROUP_COL = 33

# 输出文件名: 奥特莱推荐-<国家>-<日期> - <城市>.xlsx; 分组值形如 US-昆明 / US-深圳
OUTPUT_NAME_TEMPLATE = "奥特莱推荐-{country}-{date} - {city}.xlsx"
OUTPUT_NAME_NO_COUNTRY = "奥特莱推荐-{date} - {city}.xlsx"
# 已经拆出来的文件(再放回同一目录时不当作输入)
OUTPUT_NAME_RE = re.compile(r"^奥特莱推荐-.+-\d{4}\.\d{2}\.\d{2} - .+\.xlsx$", re.IGNORECASE)

# 从文件名取日期: 2026.12.08 / 2026-12-08 / 2026年12月08日 都认, 取最后一个
DATE_RE = re.compile(r"(20\d{2})[.\-_/年](\d{1,2})[.\-_/月](\d{1,2})")

# 分组值里 国家 与 城市 的分隔符: US-昆明 → (US, 昆明)
GROUP_SEP = "-"

# Excel 文件名的非法字符换成下划线
ILLEGAL_NAME_CHARS = '\\/:*?"<>|'
