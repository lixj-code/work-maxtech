"""销量对比的数据入口层: 负责"把各来源变成统一的 list[SalesRow]"。

Excel 的读取、口径归一、日期归一、关系表匹配链、脏行删除全部收在这里;
processor 完全看不到 Excel 与文件路径。
将来接 API 时 ``sales_from_records`` 已就位, main 换一行调用即可。
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pandas as pd

from maxtech_backend.tools.sales_comparison.constants import RELATION_SHEET
from maxtech_backend.tools.sales_comparison.schemas import KEEP_COLS, SalesRow, rows_from_frame
from maxtech_backend.utils import log
from maxtech_backend.utils.excel import ExcelTool, SheetSource
from maxtech_backend.utils.sites import SITE_CODE, SITE_CODES

RELATION_END_COL = 15  # 关系表固定只读 A~O 列(前 15 列),O 之后是上月运营/组别与昆明列

# ---------------------------------------------------------------------------
# 领星「产品表现」MSKU 导出 -> 销量对比口径(2026-12-08 与用户确认)
#
# | 销量对比列 | 产品表现来源 | 处理 |
# | 销售额     | 销售额       | 原样(不扣退款, 与旧销售表现口径一致) |
# | 利润       | 订单毛利润   | 别名成「销售净毛利」(订单口径、含未结算, 最接近旧口径;
# |            |              | 结算毛利润只含已结算订单, 当期会明显偏低) |
# | 广告花费   | 广告花费     | 领星导出是正数支出, 旧口径是负数 -> 取负, 广告占比公式不变 |
# | 国家       | 国家(中文)   | 映射成站点代码(美国->US), 与关系表的「国家」对齐 |
# | 品类       | 一级分类     | 占位, 随后被关系表的「产品类目」覆盖 |
# | 销售负责人 | 负责人       | 占位, 随后被关系表的「运营」覆盖 |
# ---------------------------------------------------------------------------
PERFORMANCE_PROFIT_COL = "订单毛利润"

# 产品表现导出必须有的列(缺一不可)
PERFORMANCE_REQUIRED: list[str] = [
    "日期",
    "国家",
    "MSKU",
    "销量",
    "销售额",
    "广告花费",
    PERFORMANCE_PROFIT_COL,
    "小类排名",
]

# 中文站点名 -> 站点代码: 与关系表共用 utils/sites.py 唯一一份(否则上下游会认成两个站点)


# 匹配键口径: 关系表的「站点」即「国家」列。改口径只需动这五行。
# SKU_KEY 加站点是因为同一 MSKU 在不同国家可能对应不同 SKU(如 EU- 前缀),全局单键会取错版本。
# SPU_KEY 保持单键: 实测 (国家,SKU)→SPU 与 SKU→SPU 结果 0 行差异,加维度无收益。
SKU_KEY: tuple[str, ...] = ("国家", "MSKU")  # 关系表 -> SKU
SPU_KEY: tuple[str, ...] = ("SKU",)  # 关系表 -> SPU
OP_KEY: tuple[str, ...] = ("国家", "SKU")  # 关系表 -> 运营
CAT_KEY: tuple[str, ...] = ("SPU",)  # SPU -> 产品类目
GROUP_KEY: tuple[str, ...] = ("运营",)  # 运营 -> 组别

# 五张查找表的元组: (SKU查找, SPU查找, 产品类目查找, 运营查找, 组别查找)
Mappings = tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]

READ_WORKERS = 4  # 销售文件的并行读取数(单文件读入后约 89MB 内存)

# 清洗必需的原始列(缺一不可,缺了直接报错) —— 属于"来源长什么样"的契约, 故放 adapter 层
REQUIRED_COLS: list[str] = [
    "日期",
    "国家",
    "MSKU",
    "SKU",
    "SPU",
    "品类",
    "销售负责人",
    "销量",
    "销售额",
    "广告花费",
    "销售净毛利",
    "小类排名",
]


def _normalize_relation_columns(df: pd.DataFrame) -> pd.DataFrame:
    """把随月份变动的「X月运营/X月组别」固定为「运营/组别」"""
    rename: dict[object, str] = {}
    for col in df.columns:
        name = str(col)
        if "运营" in name and "昆明" not in name:
            rename[col] = "运营"
        elif "组别" in name and "昆明" not in name:
            rename[col] = "组别"
    return df.rename(columns=rename)


def _as_key(series: pd.Series) -> pd.Series:
    """键列统一转字符串,缺失保持 NaN。

    不能直接 ``astype(str)``: 空值会变成字符串 ``"nan"``,与关系表里真实存在的
    ``"nan"`` 文本撞键;两侧都用本函数才能保证键类型一致(数字型 MSKU 也能对上)。
    """
    return series.astype("object").map(str).where(series.notna())


def _site_code(value: object) -> str | None:
    """中文站点名 → 站点代码;已经是代码的原样保留;认不出返回 None。"""
    text = str(value).strip()
    if text in SITE_CODE:
        return SITE_CODE[text]
    return text if text in SITE_CODES else None


def _parse_rank(value: object) -> int | str | None:
    """产品表现的「小类排名」是「小类目名：排名」文本, 取冒号后的数字。

    例: ``Tool Aprons：4`` → 4; 已经就是数字的原样转 int; 空值 → None; ``-`` 保留占位。
    """
    if pd.isna(value):
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return int(value)
    text = str(value).strip()
    if text == "-":
        return "-"
    tail = re.split(r"[：:]", text)[-1]
    digits = re.sub(r"[^0-9]", "", tail)
    return int(digits) if digits else None


def normalize_performance(df: pd.DataFrame) -> pd.DataFrame:
    """把领星「产品表现」MSKU 导出的列口径整成销量对比认识的列。

    只做四件事(对照表见模块顶部注释), 不改数值本身:
    1. 「订单毛利润」别名成「销售净毛利」;
    2. 「广告花费」取负(领星导出是正数支出, 旧口径/公式按负数);
    3. 「国家」中文名映射成站点代码;
    4. 「品类」「销售负责人」用一级分类/负责人占位(后续被关系表覆盖)。

    :raises ValueError: 产品表现导出缺少必需列
    """
    missing = [col for col in PERFORMANCE_REQUIRED if col not in df.columns]
    if missing:
        raise ValueError(f"产品表现文件缺少列:{missing},实际包含 {list(df.columns)}")

    df = df.copy()
    unknown = sorted({str(value) for value in df["国家"].dropna()} - set(SITE_CODE) - SITE_CODES)
    if unknown:
        log.warn(f"产品表现里有未识别的国家:{'、'.join(unknown)};这些行会因站点匹配不上被删除")

    df["国家"] = df["国家"].map(_site_code)
    df["销售净毛利"] = df[PERFORMANCE_PROFIT_COL]
    df["广告花费"] = -pd.to_numeric(df["广告花费"], errors="coerce")
    df["小类排名"] = df["小类排名"].map(_parse_rank)
    df["销售负责人"] = df["负责人"] if "负责人" in df.columns else None
    df["品类"] = df["一级分类"] if "一级分类" in df.columns else None
    return df


@dataclass(frozen=True)
class SalesProfile:
    """一套数据源的口径: 文件 pattern、工作表、读取后的归一函数。"""

    key: str  # 命令行 --source 用
    label: str  # 来源名(页面/日志/报错里显示)
    channel: str  # 数据准备页的渠道分组
    pattern: str  # 目录里怎么认文件
    sheet: str  # 读哪张工作表
    normalize: Callable[[pd.DataFrame], pd.DataFrame] | None  # None = 列名本来就是销量对比口径
    note: str  # 一句话口径说明(页面展示)
    usecols: tuple[str, ...] = ()  # 只读这些列(导出缺列时自动回退整表)
    period_from_filename: bool = False  # 周期取文件名日期区间(月粒度导出内部日期列只有月份, 会塌缩)


JIJIA = SalesProfile(
    key="jijia",
    label="销售表现",
    channel="销售表现导出",
    pattern="*销售表现*MSKU*.xlsx",
    sheet="按月导出",
    normalize=None,
    note="积加「销售表现 MSKU」按月导出, 历史数据也带小类排名与广告花费",
    usecols=tuple(REQUIRED_COLS),
)

LINGXING = SalesProfile(
    key="lingxing",
    label="产品表现",
    channel="产品表现导出",
    pattern="产品表现*MSKU*.xlsx",
    sheet="sheet1",
    normalize=normalize_performance,
    note="领星「产品表现 MSKU」导出; 周期取文件名日期区间(月粒度导出内部日期列只有月份)",
    period_from_filename=True,  # 月粒度导出日期列只有月份, 同月多窗口会塌缩 -> 周期改从文件名取
    # 122 列的导出只用到这 12 列, 按 names 读能少转换一大半单元格
    usecols=(
        "日期",
        "国家",
        "MSKU",
        "SKU",
        "SPU",
        "销量",
        "销售额",
        "广告花费",
        PERFORMANCE_PROFIT_COL,
        "小类排名",
        "负责人",
        "一级分类",
    ),
)

PROFILES: dict[str, SalesProfile] = {profile.key: profile for profile in (JIJIA, LINGXING)}
DEFAULT_PROFILE = JIJIA


def relation_from_excel(source: SheetSource) -> pd.DataFrame:
    """读取并归一化关系表,返回匹配用的查找表(仅 adapter 内部使用)。

    只保留匹配所需列;键列统一成字符串,便于与关系表的键对齐。
    """
    with ExcelTool(source) as book:
        df = book.read_sheet(RELATION_SHEET)
    # 换月后关系表会同时含当前月(如 10月)与上月(如 9月)的运营/组别列。
    # 只保留前 15 列(A~O):J/K 是当前月运营/组别,O 之后的 9月运营/组别与昆明列一律排除,
    # 否则 _normalize_relation_columns 会把两个月都改成「运营」导致列名冲突。
    df = df.iloc[:, :RELATION_END_COL]
    df = _normalize_relation_columns(df)

    needed = ["国家", "MSKU", "SKU", "SPU", "产品类目", "运营", "组别"]
    missing = [col for col in needed if col not in df.columns]
    if missing:
        raise ValueError(f"关系表缺少列:{missing},实际包含 {list(df.columns)}")

    df = df[needed].copy()
    for col in ("国家", "MSKU", "SKU", "SPU", "运营"):
        df[col] = _as_key(df[col])
    return df


def _merge_date_range(dates: pd.Series) -> str:
    """把多个日期区间合并成一个完整周期(最早起点 ~ 最晚终点)。

    例: ``2026-09-30~2026-09-30`` 与 ``2026-10-01~2026-10-06`` → ``2026-09-30~2026-10-06``。
    """
    starts: list[str] = []
    ends: list[str] = []
    for value in dates.unique():
        text = str(value)
        if "~" in text:
            start, end = text.split("~", 1)
            starts.append(start.strip())
            ends.append(end.strip())
        else:
            starts.append(text.strip())
            ends.append(text.strip())
    return f"{min(starts)}~{max(ends)}"


def normalize_dates(df: pd.DataFrame) -> pd.DataFrame:
    """日期列若含多个日期区间:合并成一个完整周期,非最新日期行的「小类排名」清空。"""
    dates = df["日期"].dropna()
    if dates.nunique() <= 1:
        return df

    merged = _merge_date_range(dates)
    latest = dates.max()
    non_latest = df["日期"] != latest
    df = df.copy()
    df.loc[non_latest, "小类排名"] = None
    df["日期"] = merged
    return df


def _lookup(relation: pd.DataFrame, keys: Sequence[str], value: str) -> pd.Series:
    """按 ``keys`` 去重取首条,返回查找表(单键为普通索引,复合键为 MultiIndex)。

    ``value`` 为空的行不参与构建: 否则同键有多行时 ``keep="first"`` 可能取到空值行,
    让本可匹配的行被判定为未匹配。
    """
    usable = relation.dropna(subset=[*keys, value]).drop_duplicates(list(keys), keep="first")
    if len(keys) == 1:
        return usable.set_index(keys[0])[value]
    return usable.set_index(list(keys))[value]


def _build_mappings(relation: pd.DataFrame) -> Mappings:
    """构建匹配链的五张查找表,键口径见模块顶部 ``SKU_KEY`` / ``SPU_KEY`` / ``OP_KEY`` 常量。

    返回: (站点&MSKU→SKU, SKU→SPU, SPU→产品类目, 站点&SKU→运营, 运营→组别)
    """
    return (
        _lookup(relation, SKU_KEY, "SKU"),
        _lookup(relation, SPU_KEY, "SPU"),
        _lookup(relation, CAT_KEY, "产品类目"),
        _lookup(relation, OP_KEY, "运营"),
        _lookup(relation, GROUP_KEY, "组别"),
    )


def _match_index(
    df: pd.DataFrame,
    keys: Sequence[str],
    matched_sku: pd.Series | None = None,
) -> pd.Index:
    """按 ``keys`` 组装查表索引。

    键名为 ``SKU`` 且传入了 ``matched_sku`` 时取「上一步匹配出的 SKU」(链式匹配),
    否则取销售行原列值。
    """
    arrays = [
        matched_sku.astype("object").to_numpy()
        if (col == "SKU" and matched_sku is not None)
        else _as_key(df[col]).to_numpy()
        for col in keys
    ]
    return pd.MultiIndex.from_arrays(arrays) if len(arrays) > 1 else pd.Index(arrays[0])


def _apply_match(
    df: pd.DataFrame,
    mappings: Mappings,
) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series, pd.Series]:
    """执行匹配链,返回 (matched_sku, matched_spu, matched_cat, matched_op, matched_group)。"""
    msku_sku, sku_spu, spu_cat, y_sku_op, op_group = mappings
    matched_sku = pd.Series(_match_index(df, SKU_KEY).map(msku_sku), index=df.index)
    matched_spu = matched_sku.map(sku_spu)
    matched_cat = matched_spu.map(spu_cat)
    matched_op = pd.Series(_match_index(df, OP_KEY, matched_sku).map(y_sku_op), index=df.index)
    matched_group = matched_op.map(op_group)
    return matched_sku, matched_spu, matched_cat, matched_op, matched_group


def enrich_sales(
    df: pd.DataFrame,
    relation: pd.DataFrame,
    mappings: Mappings | None = None,
) -> pd.DataFrame:
    """按关系表匹配链回填 SKU/SPU/产品类目/运营/组别,删除脏数据,提取固定列。

    匹配链: 站点&MSKU→SKU→SPU→产品类目; 站点&SKU→运营→组别。
    删除规则: 运营未匹配或为文本 "0" → 删整行; SPU 未匹配 → 删整行。

    ``mappings`` 可传入已构建好的查找表(批量处理多个文件时复用), 不传则现建。
    """
    missing = [col for col in REQUIRED_COLS if col not in df.columns]
    if missing:
        raise ValueError(f"销售文件缺少列:{missing}")

    matched_sku, matched_spu, matched_cat, matched_op, matched_group = _apply_match(
        df, mappings if mappings is not None else _build_mappings(relation)
    )

    df = df.copy()
    df["SKU"] = matched_sku
    df["SPU"] = matched_spu
    df["品类"] = matched_cat
    df["销售负责人"] = matched_op
    df["组别"] = matched_group

    invalid = matched_op.isna() | (matched_op == "0") | matched_spu.isna()
    return df.loc[~invalid, KEEP_COLS]


def sales_from_excel(
    source: SheetSource,
    relation: pd.DataFrame,
    profile: SalesProfile = DEFAULT_PROFILE,
) -> list[SalesRow]:
    """单个销售文件的 Excel 入口: 读原始 sheet → 口径归一 → 日期归一 → 匹配清洗。"""
    df = _read_sales_sheet(source, profile)
    df, _ = with_period_from_filename(normalize_dates(df), source, profile)
    return rows_from_frame(enrich_sales(df, relation))


def _read_sales_sheet(source: SheetSource, profile: SalesProfile) -> pd.DataFrame:
    """读取单个销售文件的工作表, 需要时把列口径归一(利润/广告符号/站点代码)。

    ``profile.usecols`` 非空时只读用到的列; 导出缺列(改版/精简导出)则回退整表读取,
    不静默丢列。
    """
    with ExcelTool(source) as book:
        frame = None
        if profile.usecols:
            try:
                frame = book.read_sheet(profile.sheet, usecols=list(profile.usecols))
            except ValueError as exc:
                if "缺少列" not in str(exc):
                    raise
                log.warn(f"[警告] {profile.label}文件缺少 {profile.usecols} 中的列, 已回退整表读取")
        if frame is None:
            frame = book.read_sheet(profile.sheet)
    return profile.normalize(frame) if profile.normalize is not None else frame


class SalesFrameReader:
    """先开线程读销售文件, 关系表读完再清洗。

    关系表读取(约 6s)与 4 个销售文件读取(线程池约 10s)之间没有依赖, 现在两段前后
    串行等于白等一轮; 把读取提前到关系表阶段并行跑, 阶段划分与日志顺序都不变。
    """

    def __init__(
        self,
        sources: Sequence[SheetSource],
        *,
        profile: SalesProfile = DEFAULT_PROFILE,
        workers: int = READ_WORKERS,
    ) -> None:
        self.sources = list(sources)
        self.profile = profile
        count = max(1, min(workers, len(self.sources)))
        self._pool = ThreadPoolExecutor(max_workers=count)
        self._futures = [self._pool.submit(_read_sales_sheet, src, profile) for src in self.sources]

    def load(
        self,
        relation: pd.DataFrame,
        *,
        want_dump: bool = False,
        on_file: Callable[[int, int, str, int, int], None] | None = None,
    ) -> tuple[list[SalesRow], pd.DataFrame | None]:
        """等读取结果 → 归一日期 → 匹配清洗 → (可选)匹配明细。"""
        mappings = _build_mappings(relation)
        rows: list[SalesRow] = []
        parts: list[pd.DataFrame] = []
        try:
            for index, (src, future) in enumerate(
                zip(self.sources, self._futures, strict=True), start=1
            ):
                raw = future.result()
                before = len(rows)
                # 周期优先取文件名区间(领星月粒度导出内部日期列只有月份, 同月多窗口会塌缩);
                # normalize_dates 仍保留: 内部多日期时清空非最新行的「小类排名」。
                cleaned, _ = with_period_from_filename(normalize_dates(raw), src, self.profile)
                rows.extend(rows_from_frame(enrich_sales(cleaned, relation, mappings)))
                if want_dump:
                    # 明细保留原始日期/小类排名, 另加「周期(文件名)」列供核对
                    part = dump_sales_file(raw, relation, mappings)
                    part["来源文件"] = _source_name(src)
                    part["周期(文件名)"] = period_from_filename(src) or ""
                    parts.append(part)
                if on_file is not None:
                    on_file(
                        index, len(self.sources), _source_name(src), len(raw), len(rows) - before
                    )
                del raw
        finally:
            self._pool.shutdown(wait=False, cancel_futures=True)

        matched = pd.concat(parts, ignore_index=True) if parts else None
        return rows, matched

    def cancel(self) -> None:
        """关系表阶段失败时收尾: 仍在读的任务不再等, 线程随进程退出。"""
        self._pool.shutdown(wait=False, cancel_futures=True)


def load_sales(
    sources: Sequence[SheetSource],
    relation: pd.DataFrame,
    *,
    want_dump: bool = False,
    on_file: Callable[[int, int, str, int, int], None] | None = None,
    profile: SalesProfile = DEFAULT_PROFILE,
) -> tuple[list[SalesRow], pd.DataFrame | None]:
    """一次读取所有销售文件, 返回 (进入对比层的行, 匹配明细或 None)。

    主流程与匹配明细共用同一份读取结果、同一套映射表。原实现两条路径各自重读
    关系表与 4 个销售文件、各建一遍映射, 在 15MB 级文件上占掉总耗时的一半。

    读取、归一、匹配、匹配明细按文件并行(线程池): calamine 是 Rust 实现, 读取期间
    释放 GIL; 匹配/明细是 pandas 的 C 层运算, 四个文件一起跑比逐个串行快一倍多。

    ``on_file`` 是网站侧的可选进度回调 ``(index, total, name, rows_in, rows_kept)``,
    在每个文件读取并清洗完成后调用; CLI 不传, 行为与改动前逐字一致。

    需要与关系表读取并行的调用方(网页编排)直接用 :class:`SalesFrameReader`:
    先建 reader 再读关系表, 读完调 ``reader.load(...)``。
    """
    reader = SalesFrameReader(sources, profile=profile)
    return reader.load(relation, want_dump=want_dump, on_file=on_file)


def sales_from_records(records: Sequence[dict]) -> list[SalesRow]:
    """API/字典入口(将来接后端时用): 字段名与 SalesRow 一致即可,换源只改 main 一行。

    例: ``rows = sales_from_records(response.json())`` —— processor 无需任何改动。
    """
    return [SalesRow.model_validate(record) for record in records]


def _mark_removal(
    matched_sku: pd.Series,
    matched_spu: pd.Series,
    matched_op: pd.Series,
) -> pd.Series:
    """按匹配结果标记删除原因,保留则为空字符串。"""
    reason = pd.Series("", index=matched_sku.index, dtype=object)
    reason[matched_sku.isna()] = "站点+MSKU未匹配"
    reason[matched_sku.notna() & matched_spu.isna()] = "SPU未匹配"
    reason[matched_spu.notna() & matched_op.isna()] = "运营未匹配"
    reason[matched_spu.notna() & (matched_op == "0")] = "运营为0"
    return reason


def dump_sales_file(
    df: pd.DataFrame,
    relation: pd.DataFrame,
    mappings: Mappings | None = None,
) -> pd.DataFrame:
    """导出单个销售文件的匹配明细,用于人工核对。

    不覆盖原始数据: 日期/小类排名复制一列后处理,匹配结果追加在后面,
    并额外加「删除原因」「状态」两列标记哪些行会被删、为什么删。
    """
    missing = [col for col in REQUIRED_COLS if col not in df.columns]
    if missing:
        raise ValueError(f"销售文件缺少列:{missing}")

    out = df[REQUIRED_COLS].copy()

    # 日期归一: 复制列处理,原始日期/小类排名保持不动
    dates = out["日期"].dropna()
    if dates.nunique() > 1:
        merged = _merge_date_range(dates)
        latest = dates.max()
        out["日期_处理后"] = merged
        out["小类排名_处理后"] = np.where(out["日期"] == latest, out["小类排名"], np.nan)
    else:
        out["日期_处理后"] = out["日期"]
        out["小类排名_处理后"] = out["小类排名"]

    # 匹配链(与 enrich_sales 共用同一套映射)
    matched_sku, matched_spu, matched_cat, matched_op, matched_group = _apply_match(
        out, mappings if mappings is not None else _build_mappings(relation)
    )
    out["匹配SKU"] = matched_sku
    out["匹配SPU"] = matched_spu
    out["匹配产品类目"] = matched_cat
    out["匹配运营"] = matched_op
    out["匹配组别"] = matched_group

    reason = _mark_removal(matched_sku, matched_spu, matched_op)
    out["删除原因"] = reason
    out["状态"] = np.where(reason == "", "保留", "删除")
    return out


def _source_name(source: SheetSource) -> str:
    """从 SheetSource 提取文件名(路径取 basename,文件对象取 name 属性)。"""
    if isinstance(source, (str, os.PathLike)):
        return os.path.basename(os.fspath(source))
    name = getattr(source, "name", None)
    return str(name) if name else "上传文件"


# 文件名里的周期区间: 领星导出形如「产品表现 MSKU 月 2025.12.06-2025.12.12 全站.xlsx」。
# 同时吃 ``.`` 与 ``-`` 作日期内分隔、``-`` 与 ``~`` 作区间分隔; 跨月窗口原样保留起止。
_PERIOD_IN_NAME = re.compile(
    r"(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})\s*[-~]\s*(\d{4})[.\-](\d{1,2})[.\-](\d{1,2})"
)


def period_from_filename(source: SheetSource) -> str | None:
    """从文件名提取周期区间, 统一成 ``YYYY-MM-DD~YYYY-MM-DD``。

    文件名里的区间是用户下单时定的导出窗口, 比 Excel 内部「日期」列可靠:
    月粒度导出时内部列只有 ``2025-12`` 这样的月份标签, 同一月的多个窗口会塌缩成一个,
    导致对比层拿不到 4 个周期。跨月窗口(如 ``2025.11.29-2025.12.05``)保留完整起止,
    无需特殊分支。解析不出来返回 None, 调用方回退到 Excel 内部日期列。
    """
    match = _PERIOD_IN_NAME.search(_source_name(source))
    if match is None:
        return None
    y1, m1, d1, y2, m2, d2 = (int(part) for part in match.groups())
    return f"{y1:04d}-{m1:02d}-{d1:02d}~{y2:04d}-{m2:02d}-{d2:02d}"


def with_period_from_filename(
    df: pd.DataFrame, source: SheetSource, profile: SalesProfile
) -> tuple[pd.DataFrame, str | None]:
    """按 profile 开关用文件名周期覆盖「日期」列, 返回 (df, 周期或 None)。

    只在 ``profile.period_from_filename`` 开启时生效(当前仅领星)。返回副本, 不动原始
    DataFrame —— 匹配明细仍要用 Excel 内部日期判断「最新月排名」。解析失败回退并告警。
    """
    if not profile.period_from_filename:
        return df, None
    period = period_from_filename(source)
    if period is None:
        log.warn(
            f"[警告] {_source_name(source)} 文件名里没有可识别的日期区间, "
            f"周期仍取 Excel 内部「日期」列"
        )
        return df, None
    out = df.copy()
    out["日期"] = period
    return out, period


def dump_matched(
    relation_source: SheetSource,
    sales_sources: Sequence[SheetSource],
    profile: SalesProfile = DEFAULT_PROFILE,
) -> pd.DataFrame:
    """导出所有销售文件的匹配明细(合并一张表),用于核对匹配是否正确。

    每行附带「来源文件」列,标记该行来自哪个销售文件,便于人工核对。
    批量跑版请用 ``load_sales(want_dump=True)``: 那份实现与主流程共用一次读取与一套映射。
    """
    relation = relation_from_excel(relation_source)
    mappings = _build_mappings(relation)
    parts: list[pd.DataFrame] = []
    for src in sales_sources:
        with ExcelTool(src) as book:
            df = book.read_sheet(profile.sheet)
        if profile.normalize is not None:
            df = profile.normalize(df)
        part = dump_sales_file(df, relation, mappings)
        part["来源文件"] = _source_name(src)
        part["周期(文件名)"] = period_from_filename(src) or ""
        parts.append(part)
    if not parts:
        raise ValueError("没有可处理的销售文件")
    return pd.concat(parts, ignore_index=True)
