"""
Excel 读写工具: 统一封装 sheet 读取与内存写出,供各业务脚本复用。

读取默认用 calamine,写出用 xlsxwriter;
读取遇到兼容问题时把 ``READ_ENGINE`` 换成 ``"openpyxl"`` 即可。

约定: 给出的 sheet 名或列名不存在时一律直接报错,不做静默忽略
"""

from __future__ import annotations

import re
import zipfile
from collections.abc import Mapping, Sequence
from io import BytesIO
from os import PathLike
from pathlib import Path
from typing import BinaryIO, Self

import pandas as pd
import xlsxwriter

from maxtech_backend.utils import log

READ_ENGINE = "calamine"  # 可选值: "calamine"(快) / "openpyxl"(兼容性最好)

# 超过这个单元格数就改用"手写 sheet XML"的大表写法:
# xlsxwriter 逐格调度约 4.6 微秒/格, 大表(百万格级)要十秒以上; 手写 XML 约 1 微秒/格。
BULK_CELLS = 200_000

_XML_BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SHEET_PART = re.compile(r"xl/worksheets/sheet(\d+)\.xml")
_SST_PART = "xl/sharedStrings.xml"
_SST_CONTENT = (
    '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.spreadsheetml.sharedStrings+xml"/>'
)
_SST_REL = (
    '<Relationship Id="rIdSst" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/sharedStrings" Target="sharedStrings.xml"/>'
)

SheetSource = str | PathLike[str] | BinaryIO


def detect_format(source: SheetSource) -> str:
    """按扩展名判定格式: csv / xlsx(含 xls, 两者都走 calamine)。"""
    if isinstance(source, (str, PathLike)):
        return "csv" if Path(str(source)).suffix.lower() == ".csv" else "xlsx"
    return "xlsx"  # 字节流只可能是 xlsx


class _CsvTable:
    """把单个 csv 当成"只有一张表的工作簿"来读。

    sheet 名用文件名词干,便于日志里认出是哪个文件;工具请求别的 sheet 名时不静默,
    往 stderr 打一行警告(worker 的 _LogPipe 会把它变成网页日志的 warn 级)。
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self.stem = path.stem
        self._warned = False

    def _sep(self) -> str:
        with open(self.path, "rb") as handle:
            head = handle.readline()
        text = head.decode("utf-8", "ignore")
        # 只做这一个启发式: 首行没有逗号但有 tab 时按 tab 切; 不做全量 sniff(单列数据会被误判)
        return "\t" if ("," not in text and "\t" in text) else ","

    def read(self, *, header: int = 0, nrows: int | None = None) -> pd.DataFrame:
        if header != 0:
            raise ValueError(f"csv 不支持多级表头(header={header}),请改用 xlsx/xls")
        sep = self._sep()
        error: Exception | None = None
        for encoding in ("utf-8-sig", "gbk", "utf-8"):
            try:
                frame = pd.read_csv(self.path, encoding=encoding, sep=sep, header=0, nrows=nrows)
            except UnicodeDecodeError as exc:
                error = exc
                continue
            log.warn(f"[信息] 读取 {self.path.name} 使用编码 {encoding}")
            if frame.empty and not list(frame.columns):
                raise ValueError(f"csv 没有数据行: {self.path}")
            return frame
        raise ValueError(f"csv 编码无法识别(试过 utf-8-sig / gbk / utf-8):{self.path}") from error

    def warn_degrade(self, requested: str) -> None:
        if self._warned:
            return
        self._warned = True
        log.warn(
            f"[警告] {self.path.name} 是 csv 只有一张表,"
            f"已按唯一表读入(请求的 sheet「{requested}」不存在)"
        )


class ExcelTool:
    """Excel 工作簿的读写封装,支持上下文管理器。"""

    def __init__(self, source: SheetSource, engine: str = READ_ENGINE) -> None:
        self.engine = engine
        self.format = detect_format(source)
        self._suffix = (
            Path(str(source)).suffix.lower() if isinstance(source, (str, PathLike)) else ""
        )
        self._csv: _CsvTable | None = None
        if self.format == "csv":
            self._csv = _CsvTable(Path(str(source)))
            self._book = None
        else:
            self._book = pd.ExcelFile(source, engine=engine)

    @property
    def is_xls(self) -> bool:
        """真 .xls(BIFF) 有 65,536 行/表上限,需要额外守卫。"""
        return self._suffix == ".xls"

    def sheet_names(self) -> list[str]:
        """返回工作簿里所有 sheet 名(csv 返回单元素: 文件名词干)。"""
        if self._csv is not None:
            return [self._csv.stem]
        return list(self._book.sheet_names)

    def read_sheet(
        self,
        sheet_name: str,
        usecols: Sequence[str] | None = None,
        nrows: int | None = None,
        header: int = 0,
    ) -> pd.DataFrame:
        """读取指定 sheet,可按给定顺序只取部分列。

        :param header: 表头行下标,多级表头时取实际字段名所在行(如三级表头取 2)
        :raises ValueError: sheet 不存在,或 ``usecols`` 里的列不在表中
        """
        self._require_sheet(sheet_name)  # 不先校验的话,pandas 只抛英文错误,定位不到是哪张表
        if self._csv is not None:
            frame = self._csv.read(header=header, nrows=nrows)
        else:
            frame = self._book.parse(sheet_name, nrows=nrows, header=header)
        if self.is_xls and len(frame) >= 65000:
            # xls 单表 65,536 行上限: 超限 Excel 会拆表,工具只读这一张 -> 静默丢数据
            log.warn(
                f"[警告] 「{sheet_name}」已 {len(frame):,} 行,接近 xls 单表 65,536 行上限,"
                "数据可能被拆到其他 sheet 而未被读取"
            )
        return self._select(frame, usecols, sheet=sheet_name)

    def read_sheets(
        self,
        names: Sequence[str] | None = None,
        usecols: Sequence[str] | None = None,
        nrows: int | None = None,
    ) -> dict[str, pd.DataFrame]:
        """读取多张 sheet,返回 ``{sheet 名: 数据表}``。

        ``names`` 传 ``None`` 表示读整个工作簿,返回顺序与 ``names`` 一致。
        """
        return {name: self.read_sheet(name, usecols, nrows) for name in self._resolve(names)}

    def read_concat(
        self,
        names: Sequence[str] | None = None,
        usecols: Sequence[str] | None = None,
        nrows: int | None = None,
    ) -> pd.DataFrame:
        """读取多张 sheet 并上下拼接为一张表。

        :raises ValueError: 各 sheet 的列结构不一致 —— 结构不同的表拼起来是错位的
        """
        sheets = self.read_sheets(names, usecols, nrows)
        self._require_same_columns(sheets)
        return pd.concat(sheets.values(), ignore_index=True)

    def close(self) -> None:
        """关闭底层文件句柄(csv 无句柄)。"""
        if self._book is not None:
            self._book.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    @staticmethod
    def write(sheets: Mapping[str, pd.DataFrame]) -> bytes:
        """把多张表写进内存中的 xlsx,返回字节流,调用方自行落盘。

        小表用 xlsxwriter 原生 API 逐列写,绕过 pandas.to_excel 的逐格调度;
        大表(``BULK_CELLS`` 格以上)改走 ``_write_bulk``, 手写 sheet XML, 快 2~4 倍。
        """
        frames = dict(sheets)
        bulk = sum(frame.shape[0] * frame.shape[1] for frame in frames.values()) >= BULK_CELLS
        # 大表写法把日期写成文本; 有日期列的表继续走 xlsxwriter, 保持真正的日期单元格
        bulk = bulk and not any(
            pd.api.types.is_datetime64_any_dtype(dtype)
            for frame in frames.values()
            for dtype in frame.dtypes
        )
        if bulk:
            return ExcelTool._write_bulk(frames)
        buffer = BytesIO()
        workbook = xlsxwriter.Workbook(buffer, {"in_memory": True})
        for name, frame in frames.items():
            worksheet = workbook.add_worksheet(name)
            worksheet.write_row(0, 0, [str(col) for col in frame.columns])
            for c, col_name in enumerate(frame.columns):
                # 空值统一转 None(xlsxwriter 跳过不写);数值列保持原生类型,避免写成文本
                worksheet.write_column(
                    1, c, frame[col_name].to_numpy(dtype=object, na_value=None).tolist()
                )
        workbook.close()
        return buffer.getvalue()

    # ------------------------------------------------------------ 大表写法
    @staticmethod
    def _write_bulk(frames: Mapping[str, pd.DataFrame]) -> bytes:
        """大表写出: 用 xlsxwriter 只生成骨架包(样式/属性齐全), sheet 数据换成手写 XML。

        手写 XML 的耗时几乎全在字符串拼接, 比 xlsxwriter 的逐格调度快一个量级;
        骨架仍由 xlsxwriter 生成, 保证 [Content_Types] / styles / workbook 都是合法的。
        重复文本走 sharedStrings(规则类列重复几十万次), XML 体积约为逐格内联的 1/3。
        """
        skeleton = BytesIO()
        workbook = xlsxwriter.Workbook(skeleton, {"in_memory": True})
        for name in frames:
            workbook.add_worksheet(name)
        workbook.close()

        shared = _SharedStrings()
        parts = {
            index: ExcelTool._sheet_xml(frame, shared)
            for index, frame in enumerate(frames.values(), start=1)
        }
        out = BytesIO()
        with (
            zipfile.ZipFile(BytesIO(skeleton.getvalue())) as source,
            zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as target,
        ):
            for item in source.infolist():
                data = source.read(item.filename)
                match = _SHEET_PART.fullmatch(item.filename)
                if match and int(match.group(1)) in parts:
                    data = parts[int(match.group(1))]
                elif shared.items and item.filename == "[Content_Types].xml":
                    data = (
                        data.decode("utf-8")
                        .replace("</Types>", _SST_CONTENT + "</Types>")
                        .encode("utf-8")
                    )
                elif shared.items and item.filename == "xl/_rels/workbook.xml.rels":
                    data = (
                        data.decode("utf-8")
                        .replace("</Relationships>", _SST_REL + "</Relationships>")
                        .encode("utf-8")
                    )
                target.writestr(item, data)
            if shared.items:
                target.writestr(_SST_PART, shared.xml())
        return out.getvalue()

    @staticmethod
    def _sheet_xml(frame: pd.DataFrame, shared: _SharedStrings) -> str:
        """把一张表写成 worksheet XML; 字符串进共享字符串表, 空值留空单元格。"""
        letters = [_column_letter(index) for index in range(len(frame.columns))]
        head = "".join(
            f'<c r="{letter}1" t="s"><v>{shared.ref(str(col))}</v></c>'
            for letter, col in zip(letters, frame.columns, strict=True)
        )
        rows = [f'<row r="1">{head}</row>']
        values = frame.to_numpy(dtype=object, na_value=None)
        for row_index, row in enumerate(values, start=2):
            cells = []
            for letter, value in zip(letters, row, strict=True):
                cell = _cell_xml(letter, row_index, value, shared)
                if cell:
                    cells.append(cell)
            rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{''.join(rows)}</sheetData></worksheet>"
        )

    def _resolve(self, names: Sequence[str] | None) -> list[str]:
        """把 ``None`` 解析为全部 sheet,并校验指定的 sheet 都存在。"""
        if names is None:
            return self.sheet_names()

        for name in names:
            self._require_sheet(name)
        return list(names)

    def _require_sheet(self, name: str) -> None:
        """校验 sheet 存在,不存在则抛 ``ValueError``(csv 只有一张表,降级并留痕)。"""
        if self._csv is not None:
            if name != self._csv.stem:
                self._csv.warn_degrade(name)
            return
        if name not in self._book.sheet_names:
            raise ValueError(f"工作簿缺少 sheet:{name},实际包含 {self.sheet_names()}")

    @staticmethod
    def select_columns(
        frame: pd.DataFrame, usecols: Sequence[str] | None, *, sheet: str
    ) -> pd.DataFrame:
        """按给定顺序选列,缺列直接报错。

        供「已经读到内存、只是想按契约挑列」的调用方使用(如三合一并行读三张表后
        再统一按表头选列),不必为了 usecols 重新解析一遍文件。
        """
        return ExcelTool._select(frame, usecols, sheet=sheet)

    @staticmethod
    def _select(frame: pd.DataFrame, usecols: Sequence[str] | None, *, sheet: str) -> pd.DataFrame:
        """按需选列,``usecols`` 里有列不在表中则抛 ``ValueError``。"""
        if usecols is None:
            return frame

        missing = [col for col in usecols if col not in frame.columns]
        if missing:
            raise ValueError(f"sheet [{sheet}] 缺少列:{missing},实际包含 {list(frame.columns)}")
        return frame[list(usecols)]

    @staticmethod
    def _require_same_columns(sheets: Mapping[str, pd.DataFrame]) -> None:
        """校验待拼接的各表列结构一致,不一致则抛 ``ValueError``。"""
        names = list(sheets)
        if not names:
            raise ValueError("没有可拼接的 sheet")

        reference = names[0]
        expected = list(sheets[reference].columns)
        for name in names[1:]:
            actual = list(sheets[name].columns)
            if actual != expected:
                raise ValueError(
                    f"sheet [{name}] 的列与 [{reference}] 不一致:期望 {expected},实际 {actual}"
                )


# ---------------------------------------------------------------- 大表写出的辅助函数
class _SharedStrings:
    """共享字符串表: 同一文本只存一次, 单元格里只放索引(规则类列重复几十万次)。"""

    __slots__ = ("items", "index", "count")

    def __init__(self) -> None:
        self.items: list[str] = []
        self.index: dict[str, int] = {}
        self.count = 0  # 字符串单元格总数(含表头)

    def ref(self, text: str) -> int:
        self.count += 1
        found = self.index.get(text)
        if found is None:
            found = len(self.items)
            self.index[text] = found
            self.items.append(text)
        return found

    def xml(self) -> str:
        body = "".join(f"<si><t>{_xml_text(text)}</t></si>" for text in self.items)
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{self.count}" uniqueCount="{len(self.items)}">{body}</sst>'
        )


def _column_letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA。"""
    letters = ""
    value = index + 1
    while value:
        value, rem = divmod(value - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _xml_text(text: str) -> str:
    """转义 XML 特殊字符, 去掉 XML 不允许的控制字符, 并按 Excel 上限截断。"""
    text = _XML_BAD.sub("", text[:32767])
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _is_missing(value: object) -> bool:
    """None / NaN / NaT / pd.NA 判空(列表等无法判空的对象按"有值"处理)。"""
    if value is None:
        return True
    if isinstance(value, float):
        return value != value
    return value is pd.NaT or value is pd.NA


def _cell_xml(letter: str, row_index: int, value: object, shared: _SharedStrings) -> str:
    """单个单元格的 XML; 空值返回空串(整格不写)。"""
    if _is_missing(value):
        return ""
    reference = f"{letter}{row_index}"
    if isinstance(value, bool):
        return f'<c r="{reference}" t="b"><v>{int(value)}</v></c>'
    if isinstance(value, int):
        return f'<c r="{reference}"><v>{value}</v></c>'
    if isinstance(value, float):
        if value != value:  # NaN
            return ""
        if value in (float("inf"), float("-inf")):
            return f'<c r="{reference}" t="s"><v>{shared.ref(str(value))}</v></c>'
        if value.is_integer():
            return f'<c r="{reference}"><v>{int(value)}</v></c>'
        return f'<c r="{reference}"><v>{value!r}</v></c>'
    text = value if isinstance(value, str) else str(value)
    return f'<c r="{reference}" t="s"><v>{shared.ref(text)}</v></c>'
