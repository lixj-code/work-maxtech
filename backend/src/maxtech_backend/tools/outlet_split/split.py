"""结果表 → 按「分组」拆成多个单表: 只留结果(A-AF)、不带公式、保留颜色。

做法是"照抄一份新的小表"而不是"复制整个工作簿再删行":
- 值取 ``data_only=True`` 的缓存结果, 原先的公式一个都不带出来;
- 每格的数字格式 / 字体 / 填充色 / 边框 / 对齐一并抄, 并把源工作簿主题(theme1.xml)
  原样塞进产物, 这样 WPS/Excel 里看到的就是原来的配色(几个浅橙/浅灰底纹);
- 列宽、行高、冻结窗格从 sheet XML 的 ``<cols>`` / ``<pane>`` / ``<row r="1">`` 里抄。

源工作簿 30MB+、另外四张表(关系表/运营表/费用分析/SKU利润表)几十万行,
所以只以 read_only 方式读 ``Sheet1``, 不把整本工作簿解析进内存。
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.utils import get_column_letter

from maxtech_backend.tools.outlet_split.constants import (
    DATE_RE,
    FALLBACK_GROUP_COL,
    GROUP_HEADER,
    GROUP_SEP,
    ILLEGAL_NAME_CHARS,
    OUTPUT_NAME_NO_COUNTRY,
    OUTPUT_NAME_TEMPLATE,
    SHEET_NAME,
)


@dataclass
class Cell:
    """一格的样子: 值 + 六项样式, 不引用源工作簿, 关掉源文件后照样能写。"""

    value: Any
    number_format: str
    font: Any
    fill: Any
    border: Any
    alignment: Any
    protection: Any


@dataclass
class Layout:
    widths: dict[int, tuple[float, bool]] = field(default_factory=dict)  # 列号 → (宽, 是否隐藏)
    freeze: str | None = None
    header_height: float | None = None
    default_row_height: float | None = None


@dataclass
class Sheet1:
    path: Path
    title: str
    group_index: int  # 1 起
    output_cols: int
    header: list[Cell]
    groups: dict[str, list[list[Cell]]]
    blank_group_rows: int
    rows_total: int
    layout: Layout
    theme: bytes | None


def _snapshot(cell: Any) -> Cell:
    """读格子的值与样式; 整格空的 ``EmptyCell`` 没有样式属性, 一律按默认处理。"""
    return Cell(
        value=getattr(cell, "value", None),
        number_format=getattr(cell, "number_format", None) or "General",
        font=getattr(cell, "font", None),
        fill=getattr(cell, "fill", None),
        border=getattr(cell, "border", None),
        alignment=getattr(cell, "alignment", None),
        protection=getattr(cell, "protection", None),
    )


# ------------------------------------------------------------------ 定位输入
def is_candidate(path: Path) -> bool:
    """同一目录里还躺着统一字段产物、已拆好的文件、xls/csv, 这些都不算输入。"""
    from maxtech_backend.tools.outlet_split.constants import EXCLUDE_KEYWORDS, OUTPUT_NAME_RE

    if path.suffix.lower() not in (".xlsx", ".xlsm"):
        return False
    if any(word in path.name for word in EXCLUDE_KEYWORDS):
        return False
    return not OUTPUT_NAME_RE.match(path.name)


def parse_date(stem: str) -> str | None:
    """文件名里的日期 → ``2026.12.08``; 取最后一个匹配, 认 年月日/横线/点。"""
    matches = DATE_RE.findall(stem)
    if not matches:
        return None
    year, month, day = matches[-1]
    return f"{year}.{int(month):02d}.{int(day):02d}"


def split_group_key(key: str) -> tuple[str, str]:
    """``US-昆明`` → (US, 昆明); 没有分隔符时当城市名, 国家留空。"""
    text = key.strip()
    if GROUP_SEP in text:
        country, city = text.split(GROUP_SEP, 1)
        return country.strip(), city.strip()
    return "", text


def safe_name(text: str) -> str:
    cleaned = "".join("_" if ch in ILLEGAL_NAME_CHARS else ch for ch in text).strip()
    return cleaned or "未分组"


def output_name(key: str, date: str) -> str:
    country, city = split_group_key(key)
    if country:
        return OUTPUT_NAME_TEMPLATE.format(
            country=safe_name(country), date=date, city=safe_name(city)
        )
    return OUTPUT_NAME_NO_COUNTRY.format(date=date, city=safe_name(city))


# ------------------------------------------------------------------ sheet XML 布局
def _sheet_xml_path(archive: zipfile.ZipFile, sheet_name: str) -> str:
    """workbook.xml + rels 里找到该 sheet 的 xml 路径(通常是 xl/worksheets/sheet1.xml)。"""
    workbook_xml = archive.read("xl/workbook.xml").decode("utf-8", "ignore")
    sheet_tag = None
    for match in re.finditer(r"<sheet[^>]*/>", workbook_xml):
        tag = match.group(0)
        if f'name="{sheet_name}"' in tag or f"name='{sheet_name}'" in tag:
            sheet_tag = tag
            break
    if sheet_tag is None:
        raise ValueError(f"工作簿里没有工作表「{sheet_name}」")
    rid = re.search(r'r:id="(\w+)"', sheet_tag) or re.search(r'id="(\w+)"', sheet_tag)
    rels_xml = archive.read("xl/_rels/workbook.xml.rels").decode("utf-8", "ignore")
    if rid is not None:
        for match in re.finditer(r"<Relationship[^>]*/>", rels_xml):
            tag = match.group(0)
            if f'Id="{rid.group(1)}"' not in tag:
                continue
            target = re.search(r'Target="([^"]+)"', tag)
            if target:
                raw = target.group(1).lstrip("/")
                return raw if raw.startswith("xl/") else f"xl/{raw}"
    # 兜底: 按 workbook 里的 sheet 顺序找 sheetN.xml
    order = [m.group(0) for m in re.finditer(r"<sheet[^>]*/>", workbook_xml)]
    index = next((i for i, tag in enumerate(order, start=1) if tag == sheet_tag), 1)
    return f"xl/worksheets/sheet{index}.xml"


def _read_head(
    archive: zipfile.ZipFile,
    xml_path: str,
    stop: bytes,
    limit: int = 4 << 20,
    extra: int = 8192,
) -> bytes:
    """读到 ``stop`` 标记为止(列宽/窗格都在 sheetData 之前, 不必读 2MB 的数据区)。

    ``extra`` 再多读一点, 免得表头 ``<row r="1">`` 正好卡在标记后面被切掉。
    """
    chunks: list[bytes] = []
    size = 0
    with archive.open(xml_path) as handle:
        while size < limit:
            chunk = handle.read(1 << 16)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            if stop in b"".join(chunks[-2:]):
                tail = handle.read(extra)
                if tail:
                    chunks.append(tail)
                break
    return b"".join(chunks)


def _attr(tag: bytes, name: str) -> str | None:
    match = re.search(rf'{name}="([^"]*)"'.encode(), tag)
    return match.group(1).decode() if match else None


def read_layout(archive: zipfile.ZipFile, xml_path: str) -> Layout:
    layout = Layout()
    head = _read_head(archive, xml_path, b"<sheetData")
    cols = re.search(rb"<cols>.*?</cols>", head, re.S)
    if cols:
        for tag in re.finditer(rb"<col[^>]*/>", cols.group(0)):
            low = _attr(tag.group(0), "min")
            high = _attr(tag.group(0), "max")
            width = _attr(tag.group(0), "width")
            hidden = _attr(tag.group(0), "hidden")
            if low is None or width is None:
                continue
            start = int(low)
            end = int(high or low)
            for column in range(start, end + 1):
                layout.widths[column] = (float(width), hidden in ("1", "true"))
    pane = re.search(rb"<pane[^>]*/>", head)
    if pane and _attr(pane.group(0), "state") in ("frozen", "frozenSplit"):
        layout.freeze = _attr(pane.group(0), "topLeftCell")
    fmt = re.search(rb"<sheetFormatPr[^>]*/>", head)
    if fmt:
        default_row = _attr(fmt.group(0), "defaultRowHeight")
        if default_row:
            layout.default_row_height = float(default_row)
    header_row = re.search(rb'<row r="1"[^>]*>', head)
    if header_row:
        height = _attr(header_row.group(0), "ht")
        if height:
            layout.header_height = float(height)
    return layout


# ------------------------------------------------------------------ 读 Sheet1
def read_sheet1(
    path: Path,
    progress: Callable[[int, int], None] | None = None,
) -> Sheet1:
    """只读 ``Sheet1``: 表头 + 每行(值+样式) + 分组键 + 版式 + 主题。

    :raises ValueError: 文件打不开 / 没有 Sheet1 / 找不到分组列 / 分组列没有缓存值
    """
    with zipfile.ZipFile(path) as archive:
        xml_path = _sheet_xml_path(archive, SHEET_NAME)
        layout = read_layout(archive, xml_path)

    try:
        book = load_workbook(path, data_only=True, read_only=True)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        raise ValueError(f"结果表打不开: {exc}") from exc
    if SHEET_NAME not in book.sheetnames:
        book.close()
        raise ValueError(f"结果表里没有工作表「{SHEET_NAME}」")
    theme = book.loaded_theme
    sheet = book[SHEET_NAME]
    try:
        header: list[Cell] = []
        group_index = 0
        for cell in next(sheet.iter_rows(min_row=1, max_row=1), ()):
            header.append(_snapshot(cell))
            label = str(cell.value).strip() if cell.value is not None else ""
            if label == GROUP_HEADER and not group_index:
                group_index = len(header)
        if not group_index:
            group_index = FALLBACK_GROUP_COL
            if len(header) < group_index:
                raise ValueError(
                    f"表头里没有「{GROUP_HEADER}」列, 也读不到第 {FALLBACK_GROUP_COL} 列"
                )
        output_cols = group_index - 1
        if output_cols < 1:
            raise ValueError(f"「{GROUP_HEADER}」列在第 {group_index} 列, 前面没有可输出的列")

        groups: dict[str, list[list[Cell]]] = {}
        blank_group_rows = 0
        rows_total = 0
        max_row = sheet.max_row or 1
        for offset, row in enumerate(
            sheet.iter_rows(min_row=2, max_row=max_row, max_col=group_index), start=1
        ):
            cells = [_snapshot(cell) for cell in row]
            if len(cells) < group_index:
                cells.extend(
                    Cell(None, "General", None, None, None, None, None)
                    for _ in range(group_index - len(cells))
                )
            key_cell = cells[group_index - 1]
            key = str(key_cell.value).strip() if key_cell.value is not None else ""
            if all(cell.value is None for cell in cells[:output_cols]) and not key:
                continue  # 整行空白
            rows_total += 1
            if not key:
                blank_group_rows += 1
                continue
            groups.setdefault(key, []).append(cells[:output_cols])
            if progress is not None and offset % 200 == 0:
                progress(offset, max_row - 1)
    finally:
        book.close()

    if rows_total == 0:
        raise ValueError("Sheet1 里没有数据行")
    if not groups:
        raise ValueError(
            f"「{GROUP_HEADER}」列没有值: 结果表可能没算过(工具读的是保存时的缓存值), "
            "请用 Excel/WPS 打开、重算并保存后再拆"
        )
    if progress is not None:
        progress(rows_total, rows_total)
    return Sheet1(
        path=path,
        title=SHEET_NAME,
        group_index=group_index,
        output_cols=output_cols,
        header=header[:output_cols],
        groups=groups,
        blank_group_rows=blank_group_rows,
        rows_total=rows_total,
        layout=layout,
        theme=theme,
    )


# ------------------------------------------------------------------ 写单个分组
def _write_cell(target: Any, cell: Cell) -> None:
    target.value = cell.value
    if cell.number_format and cell.number_format != "General":
        target.number_format = cell.number_format
    if cell.font is not None:
        target.font = cell.font
    if cell.fill is not None:
        target.fill = cell.fill
    if cell.border is not None:
        target.border = cell.border
    if cell.alignment is not None:
        target.alignment = cell.alignment
    if cell.protection is not None:
        target.protection = cell.protection


def write_group(source: Sheet1, rows: list[list[Cell]], path: Path) -> Path:
    """一个分组 → 一个 xlsx: 表头 + 该组所有行, 值+样式照抄, 保存后登记。"""
    book = Workbook()
    if source.theme:
        book.loaded_theme = source.theme  # 主题色(浅橙/浅灰底纹)跟着源表走
    sheet = book.active
    sheet.title = source.title
    layout = source.layout
    if layout.default_row_height:
        sheet.sheet_format.defaultRowHeight = layout.default_row_height
    for column, (width, hidden) in layout.widths.items():
        if column > source.output_cols:
            continue
        letter = get_column_letter(column)
        sheet.column_dimensions[letter].width = width
        if hidden:
            sheet.column_dimensions[letter].hidden = True
    if layout.header_height:
        sheet.row_dimensions[1].height = layout.header_height
    if layout.freeze:
        sheet.freeze_panes = layout.freeze

    for column, cell in enumerate(source.header, start=1):
        _write_cell(sheet.cell(row=1, column=column), cell)
    for row_number, row in enumerate(rows, start=2):
        for column, cell in enumerate(row, start=1):
            _write_cell(sheet.cell(row=row_number, column=column), cell)

    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return path


def file_date(path: Path) -> str:
    """文件名的日期 → 退到修改时间(只看日期部分)。"""
    parsed = parse_date(path.stem)
    if parsed:
        return parsed
    return datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y.%m.%d")
