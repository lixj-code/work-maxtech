"""直接解析 xlsx 的 XML 读取「库存监测」: 值 + 填充色 + 数字格式 + 批注。

openpyxl 要整本建对象模型, 一个 30 MB 的站点表光加载样式就要 40 秒;
而我们要的只是 11 列的值和它们的 fill / numFmt / 批注。这里用 zipfile + iterparse
流式扫一遍 sheet XML, 只保留目标列, 同样的表通常 2~5 秒读完。

解析口径与 openpyxl 对齐:
- 值: 共享字符串 / 内联字符串 / 公式缓存值 / 数字;
- 样式: ``cellXfs[s]`` → ``fillId``(fills) + ``numFmtId``(内置表或自定义 numFmts);
- 批注: worksheet rels 指向的 ``comments*.xml``。

注意: 标准库的 iterparse 在子元素 end 事件之后会丢弃它的文本, 所以文本一律在
``<v>`` / ``<t>`` 自己的 end 事件里取, 不能等父元素结束时再回头读。
"""

from __future__ import annotations

import html
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree.ElementTree import ElementTree, iterparse

from openpyxl.comments import Comment
from openpyxl.styles import Color, PatternFill
from openpyxl.styles.numbers import BUILTIN_FORMATS

from maxtech_backend.tools.inventory_summary.constants import COLUMNS, norm_header
from maxtech_backend.tools.inventory_summary.reader import (
    CellStyle,
    RowData,
    Table,
    site_from_filename,
)

_MSKU_INDEX = next(index for index, column in enumerate(COLUMNS) if column.field == "msku")
_OPERATOR_INDEX = next(index for index, column in enumerate(COLUMNS) if column.field == "operator")


def _local(tag: str) -> str:
    """去掉命名空间: ``{...}row`` → ``row``。"""
    return tag.rsplit("}", 1)[-1]


def _attr(element, name: str) -> str | None:
    """按本地名取属性(``r:id`` 这类带命名空间的也能取到)。"""
    for key, value in element.attrib.items():
        if _local(key) == name:
            return value
    return None


def _column_letter(ref: str) -> str:
    match = re.match(r"([A-Z]+)", ref or "")
    return match.group(1) if match else ""


def _row_number(ref: str) -> int | None:
    match = re.search(r"(\d+)$", ref or "")
    return int(match.group(1)) if match else None


def _next_letter(letter: str) -> str:
    """A → B, Z → AA(单元格缺 r 属性时按位置顺延)。"""
    if not letter:
        return "A"
    chars = list(letter)
    index = len(chars) - 1
    while index >= 0:
        if chars[index] != "Z":
            chars[index] = chr(ord(chars[index]) + 1)
            return "".join(chars)
        chars[index] = "A"
        index -= 1
    return "A" + "".join(chars)


@dataclass
class _Styles:
    fills: list[tuple[str, Color, Color] | None] = field(default_factory=list)
    fill_ids: list[int] = field(default_factory=list)  # cellXfs 下标 → fills 下标
    num_formats: list[str] = field(default_factory=list)


def _color(element) -> Color | None:
    if element is None:
        return None
    rgb = _attr(element, "rgb")
    if rgb:
        return Color(rgb=rgb.upper())
    theme = _attr(element, "theme")
    if theme is not None:
        return Color(theme=int(theme), tint=float(_attr(element, "tint") or 0))
    indexed = _attr(element, "indexed")
    if indexed is not None:
        return Color(indexed=int(indexed), tint=float(_attr(element, "tint") or 0))
    return None


def _child(root, name: str):
    return next((element for element in root if _local(element.tag) == name), None)


def _parse_styles(archive: zipfile.ZipFile) -> _Styles:
    if "xl/styles.xml" not in archive.namelist():
        return _Styles(fills=[None], num_formats=["General"])

    root = ElementTree().parse(archive.open("xl/styles.xml"))
    custom: dict[int, str] = {}
    fills: list[tuple[str, Color, Color] | None] = []
    num_formats: list[str] = []

    num_fmts = _child(root, "numFmts")
    if num_fmts is not None:
        for element in num_fmts:
            if _local(element.tag) == "numFmt":
                custom[int(_attr(element, "numFmtId") or 0)] = (
                    _attr(element, "formatCode") or "General"
                )

    fills_node = _child(root, "fills")
    if fills_node is not None:
        for pattern in fills_node:
            if _local(pattern.tag) != "fill":
                continue
            inner = _child(pattern, "patternFill")
            pattern_type = _attr(inner, "patternType") if inner is not None else None
            if inner is None or not pattern_type or pattern_type == "none":
                fills.append(None)
                continue
            foreground = _child(inner, "fgColor")
            background = _child(inner, "bgColor")
            fills.append(
                (
                    pattern_type,
                    _color(foreground) or Color(rgb="00000000"),
                    _color(background) or Color(rgb="FFFFFFFF"),
                )
            )

    cell_xfs = _child(root, "cellXfs")
    fill_ids: list[int] = []
    if cell_xfs is not None:
        for element in cell_xfs:
            if _local(element.tag) != "xf":
                continue
            num_fmt_id = int(_attr(element, "numFmtId") or 0)
            num_formats.append(
                str(custom.get(num_fmt_id) or BUILTIN_FORMATS.get(num_fmt_id, "General"))
            )
            fill_ids.append(int(_attr(element, "fillId") or 0))

    return _Styles(
        fills=fills or [None], fill_ids=fill_ids or [0], num_formats=num_formats or ["General"]
    )


def _parse_shared_strings(archive: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in archive.namelist():
        return []
    strings: list[str] = []
    current: list[str] | None = None
    phonetic = 0
    with archive.open("xl/sharedStrings.xml") as stream:
        for event, element in iterparse(stream, events=("start", "end")):
            tag = _local(element.tag)
            if event == "start":
                if tag == "si":
                    current = []
                elif tag == "rPh":
                    phonetic += 1
                continue
            if tag == "rPh":
                phonetic = max(0, phonetic - 1)
            elif tag == "t" and current is not None and phonetic == 0:
                current.append(element.text or "")
            elif tag == "si":
                strings.append("".join(current or []))
                current = None
                element.clear()
    return strings


def _sheet_paths(archive: zipfile.ZipFile) -> dict[str, str]:
    """sheet 名 → xl/worksheets/sheetN.xml。"""
    if "xl/workbook.xml" not in archive.namelist():
        raise ValueError("不是有效的 xlsx: 缺 xl/workbook.xml")
    rels: dict[str, str] = {}
    if "xl/_rels/workbook.xml.rels" in archive.namelist():
        root = ElementTree().parse(archive.open("xl/_rels/workbook.xml.rels"))
        for element in root.iter():
            if _local(element.tag) != "Relationship":
                continue
            rid = _attr(element, "Id")
            target = (_attr(element, "Target") or "").lstrip("/")
            if rid and target:
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                rels[rid] = target.replace("xl//", "xl/")

    mapping: dict[str, str] = {}
    root = ElementTree().parse(archive.open("xl/workbook.xml"))
    for element in root.iter():
        if _local(element.tag) != "sheet":
            continue
        name = _attr(element, "name") or ""
        target = rels.get(_attr(element, "id") or "")
        if name and target:
            mapping[name] = target
    return mapping


def _resolve_target(base: str, target: str) -> str:
    if target.startswith("/"):  # 绝对包内路径(openpyxl 写批注时用这种)
        return target.lstrip("/")
    parts = (f"{base}/{target}").split("/")
    resolved: list[str] = []
    for part in parts:
        if part == "..":
            if resolved:
                resolved.pop()
        elif part not in ("", "."):
            resolved.append(part)
    return "/".join(resolved)


def _sheet_comments(archive: zipfile.ZipFile, sheet_path: str) -> dict[str, tuple[str, str]]:
    """普通批注(ref → (文字, 作者)); 线程批注暂不解析。"""
    folder, filename = sheet_path.rsplit("/", 1)
    rels_path = f"{folder}/_rels/{filename}.rels"
    if rels_path not in archive.namelist():
        return {}
    comment_path = ""
    root = ElementTree().parse(archive.open(rels_path))
    for element in root.iter():
        if _local(element.tag) == "Relationship" and "comments" in (_attr(element, "Type") or ""):
            comment_path = _resolve_target(folder, _attr(element, "Target") or "")
    if not comment_path or comment_path not in archive.namelist():
        return {}

    root = ElementTree().parse(archive.open(comment_path))
    authors = [element.text or "" for element in root.iter() if _local(element.tag) == "author"]
    comments: dict[str, tuple[str, str]] = {}
    for element in root.iter():
        if _local(element.tag) != "comment":
            continue
        ref = _attr(element, "ref") or ""
        try:
            author = authors[int(_attr(element, "authorId") or 0)]
        except (IndexError, ValueError):
            author = ""
        text = "".join(node.text or "" for node in element.iter() if _local(node.tag) == "t")
        comments[ref] = (text, author)
    return comments


def _value_from(
    cell_type: str | None, raw: str | None, inline: list[str] | None, shared: list[str]
) -> Any:
    if cell_type == "inlineStr":
        return "".join(inline or [])
    if raw is None:
        return None
    if cell_type == "s":
        try:
            return shared[int(raw)]
        except (ValueError, IndexError):
            return None
    if cell_type in ("str", "e"):
        return raw
    if cell_type == "b":
        return raw == "1"
    text = raw.strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"-?\d+", text):
            return int(text)
        return float(text)
    except ValueError:
        return raw


_HEADER_ROW = re.compile(rb'<row\b[^>]*?\br="1"[^>]*?>(.*?)</row>', re.S)
_CELL_ANY = re.compile(rb'<c r="([A-Z]+)(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)
_CELL_STYLE = re.compile(rb'\bs="(\d+)"')
_CELL_TYPE = re.compile(rb'\bt="([^"]+)"')
_CELL_VALUE = re.compile(rb"<v>([^<]*)</v>")
_CELL_INLINE = re.compile(rb"<t[^>]*>([^<]*)</t>")
_ROW_TAG = re.compile(rb"<row\b")


def _cell_of(match: re.Match[bytes], shared: list[str]) -> tuple[Any, int]:
    """从 <c ...> 的正则匹配里取 (值, 样式下标)。"""
    attrs = match.group(3)
    body = match.group(4) or b""
    style_match = _CELL_STYLE.search(attrs)
    style_index = int(style_match.group(1)) if style_match else 0
    type_match = _CELL_TYPE.search(attrs)
    cell_type = type_match.group(1).decode() if type_match else None
    value_match = _CELL_VALUE.search(body)
    raw = html.unescape(value_match.group(1).decode()) if value_match else None
    inline = (
        [html.unescape(text.decode()) for text in _CELL_INLINE.findall(body)]
        if cell_type == "inlineStr"
        else []
    )
    return _value_from(cell_type, raw, inline, shared), style_index


def _iter_rows_fast(
    xml: bytes, shared: list[str], keep: set[str]
) -> Iterator[tuple[int, dict[str, tuple[Any, int]]]]:
    """正则直扫 sheet XML 的快速版 `_iter_rows`: 表头一次, 之后只匹配目标列。

    和 iterparse 相比避开了每行 130 多个 ``<c>`` 元素的 Python 级事件循环:
    目标列(11 列)用一条 alternation 正则直接定位, 其余 100 多列连解析都不做。
    ``keep`` 仍由调用方在拿到表头后填入(生成器此时才继续执行)。
    """
    header_block = _HEADER_ROW.search(xml)
    if header_block is None:
        raise ValueError("找不到表头行")
    header: dict[str, tuple[Any, int]] = {}
    for match in _CELL_ANY.finditer(header_block.group(1)):
        header[match.group(1).decode()] = _cell_of(match, shared)
    yield 1, header

    letters = sorted((letter for letter in keep if letter), key=len, reverse=True)
    if not letters:
        return
    alternation = b"|".join(re.escape(letter.encode()) for letter in letters)
    pattern = re.compile(rb'<c r="(' + alternation + rb')(\d+)"([^>]*?)(?:/>|>(.*?)</c>)', re.S)

    current: int | None = None
    cells: dict[str, tuple[Any, int]] = {}
    parsed_rows = 0
    for match in pattern.finditer(xml):
        row_number = int(match.group(2))
        if row_number == 1:
            continue
        if current is not None and row_number != current:
            if cells:
                parsed_rows += 1
                yield current, cells
            cells = {}
        current = row_number
        cells[match.group(1).decode()] = _cell_of(match, shared)
    if cells:
        parsed_rows += 1
        yield current, cells  # type: ignore[misc]

    # 目标列在每一行都有, 若产出明显少于 <row> 数量, 说明 XML 结构不符合预期, 交给兜底
    expected = len(_ROW_TAG.findall(xml)) - 1
    if expected > 0 and parsed_rows < expected * 0.5:
        raise ValueError(f"正则解析行数异常({parsed_rows}/{expected})")


def _iter_rows(
    archive: zipfile.ZipFile, sheet_path: str, shared: list[str], keep: set[str]
) -> Iterator[tuple[int, dict[str, tuple[Any, int]]]]:
    """逐行产出 (行号, {列字母: (值, 样式下标)})。

    ``keep`` 是外部可变的「只保留这些列」集合: 表头行解析出目标列后由调用方填入,
    之后每行只解析这 11 列, 其余 100 多列直接丢弃(这是速度的关键之一)。
    """
    row_number = 0
    cells: dict[str, tuple[Any, int]] = {}
    pending: dict[str, Any] | None = None
    with archive.open(sheet_path) as stream:
        for event, element in iterparse(stream, events=("start", "end")):
            tag = _local(element.tag)
            if event == "start":
                if tag == "row":
                    row_no = _attr(element, "r")
                    row_number = int(row_no) if row_no else row_number + 1
                elif tag == "c":
                    pending = {
                        "ref": _attr(element, "r") or "",
                        "s": int(_attr(element, "s") or 0),
                        "t": _attr(element, "t"),
                        "v": None,
                        "inline": [],
                    }
                continue

            if tag == "v" and pending is not None:
                pending["v"] = element.text
            elif tag == "t" and pending is not None:
                pending["inline"].append(element.text or "")
            elif tag == "c" and pending is not None:
                letter = _column_letter(pending["ref"])
                if not letter:
                    letter = _next_letter(next(reversed(cells)) if cells else "")
                if not keep or letter in keep:
                    cells[letter] = (
                        _value_from(pending["t"], pending["v"], pending["inline"], shared),
                        pending["s"],
                    )
                pending = None
                element.clear()
            elif tag == "row" and cells:
                yield row_number, cells
                cells = {}

    if cells:
        yield row_number, cells


def read_xlsx_table(
    path: str | Path,
    *,
    sheet: str,
    exclude_operators: tuple[str, ...],
    with_styles: bool = True,
) -> Table:
    """流式读取 xlsx, 返回与 openpyxl 版同构的 Table。"""
    path = Path(path)
    with zipfile.ZipFile(path) as archive:
        paths = _sheet_paths(archive)
        if sheet not in paths:
            raise ValueError(f"{path.name} 没有「{sheet}」sheet")
        shared = _parse_shared_strings(archive)
        styles = _parse_styles(archive)
        comments = _sheet_comments(archive, paths[sheet]) if with_styles else {}

        header_values: dict[str, tuple[Any, int]] = {}
        header_styles: list[CellStyle] = []
        target_letters: list[str] = []
        headers: list[str] = []
        missing: list[str] = []
        rows: list[RowData] = []
        skipped_empty = 0
        skipped_operator = 0
        keep: set[str] = set()

        fill_cache: dict[int, PatternFill | None] = {}
        style_cache: dict[tuple[int, str], CellStyle] = {}

        def style_of(letter: str, row_number: int, style_index: int) -> CellStyle:
            ref = f"{letter}{row_number}" if comments else ""
            key = (style_index, ref if ref in comments else "")
            cached = style_cache.get(key)
            if cached is not None:
                return cached
            num_format = (
                styles.num_formats[style_index]
                if 0 <= style_index < len(styles.num_formats)
                else "General"
            )
            fill_entry = None
            if with_styles and style_index < len(styles.fill_ids):
                fill_id = styles.fill_ids[style_index]
                if 0 <= fill_id < len(styles.fills):
                    fill_entry = styles.fills[fill_id]
            fill = None
            if fill_entry is not None:
                if style_index in fill_cache:
                    fill = fill_cache[style_index]
                else:
                    pattern_type, fg, bg = fill_entry
                    fill = PatternFill(fill_type=pattern_type, fgColor=fg, bgColor=bg)
                    fill_cache[style_index] = fill
            comment_entry = comments.get(ref) if with_styles and ref else None
            comment = (
                Comment(text=comment_entry[0], author=comment_entry[1] or "库存表汇总")
                if comment_entry
                else None
            )
            result = CellStyle(fill=fill, number_format=num_format, comment=comment)
            style_cache[key] = result
            return result

        def resolve_columns() -> None:
            nonlocal headers, missing, target_letters
            lookup: dict[str, str] = {}
            for letter, (value, _style) in header_values.items():
                key = norm_header(value)
                if key and key not in lookup:
                    lookup[key] = letter
            headers = []
            missing = []
            target_letters = []
            for column in COLUMNS:
                hit = next(
                    (
                        lookup[alias]
                        for alias in (norm_header(a) for a in column.aliases)
                        if alias in lookup
                    ),
                    None,
                )
                if hit is None:
                    headers.append(column.aliases[0])
                    missing.append(column.field)
                    target_letters.append("")
                    continue
                raw = str(header_values.get(hit, (None, 0))[0] or "").strip()
                headers.append(raw or column.aliases[0])
                target_letters.append(hit)

        header_done = False
        sheet_xml = archive.read(paths[sheet])
        for row_number, cells in _iter_rows_fast(sheet_xml, shared, keep):
            if not header_done:
                header_done = True
                header_values = cells
                resolve_columns()
                keep.update(letter for letter in target_letters if letter)
                header_styles = [
                    style_of(letter, row_number, cells.get(letter, (None, 0))[1])
                    if letter
                    else CellStyle()
                    for letter in target_letters
                ]
                if "msku" in missing or "operator" in missing:
                    raise ValueError(f"「{sheet}」缺少关键列: {', '.join(missing)}")
                continue

            values = tuple(
                cells.get(letter, (None, 0))[0] if letter else None for letter in target_letters
            )
            if all(value is None or str(value).strip() == "" for value in values):
                skipped_empty += 1
                continue
            msku = str(values[_MSKU_INDEX] or "").strip()
            if not msku:
                skipped_empty += 1
                continue
            operator = str(values[_OPERATOR_INDEX] or "").strip()
            if operator in exclude_operators:
                skipped_operator += 1
                continue

            row_styles = tuple(
                style_of(letter, row_number, cells.get(letter, (None, 0))[1])
                if letter
                else CellStyle()
                for letter in target_letters
            )
            rows.append(RowData(index=row_number, values=values, styles=row_styles))

    return Table(
        site=site_from_filename(path),
        source=path,
        headers=tuple(headers),
        header_styles=tuple(header_styles),
        rows=rows,
        skipped_empty=skipped_empty,
        skipped_operator=skipped_operator,
        missing_fields=tuple(missing),
    )
