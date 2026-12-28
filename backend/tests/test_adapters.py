"""适配层行为测试: 日期归一、匹配链、删除规则与删除原因标注。"""

from __future__ import annotations

import pandas as pd
import pytest

from maxtech_backend.tools.sales_comparison.adapters import (
    JIJIA,
    LINGXING,
    REQUIRED_COLS,
    dump_sales_file,
    enrich_sales,
    normalize_dates,
    normalize_performance,
    period_from_filename,
    with_period_from_filename,
)
from maxtech_backend.tools.sales_comparison.schemas import KEEP_COLS


def make_relation() -> pd.DataFrame:
    """匹配链覆盖四种结局: 正常命中 / MSKU 不在表 / 运营为 "0" / SKU 无 SPU。"""
    return pd.DataFrame(
        {
            "国家": ["US", "US", "US"],
            "MSKU": ["M1", "M2", "M3"],
            "SKU": ["S1", "S2", "S3"],
            "SPU": ["P1", "P2", None],
            "产品类目": ["C1", "C2", None],
            "运营": ["张三", "0", "张三"],
            "组别": ["G1", "G1", "G1"],
        }
    )


def make_sales() -> pd.DataFrame:
    specs = [
        ("M1", "S1", "P1"),  # 命中
        ("M9", "S9", "P9"),  # MSKU 不在关系表
        ("M2", "S2", "P2"),  # 运营为 "0"
        ("M3", "S3", "P3"),  # SKU 无对应 SPU
    ]
    rows = []
    for msku, sku, spu in specs:
        rows.append(
            {
                "日期": "2026-10-01~2026-10-07",
                "国家": "US",
                "MSKU": msku,
                "SKU": sku,
                "SPU": spu,
                "品类": "原始品类",
                "销售负责人": "原始负责人",
                "销量": 10.0,
                "销售额": 100.0,
                "广告花费": -10.0,
                "销售净毛利": 20.0,
                "小类排名": 5,
            }
        )
    return pd.DataFrame(rows, columns=REQUIRED_COLS)


def test_sales_profiles_match_their_exports() -> None:
    assert JIJIA.pattern == "*销售表现*MSKU*.xlsx"
    assert JIJIA.sheet == "按月导出"
    assert JIJIA.normalize is None  # 积加的列名本来就是销量对比口径
    assert LINGXING.pattern == "产品表现*MSKU*.xlsx"
    assert LINGXING.sheet == "sheet1"
    assert LINGXING.normalize is normalize_performance


def make_performance() -> pd.DataFrame:
    """领星「产品表现 MSKU」导出的最小列集(含中文站点、正数广告花费、订单毛利润)。"""
    return pd.DataFrame(
        {
            "日期": ["2026-11", "2026-11"],
            "国家": ["美国", "火星"],
            "MSKU": ["M1", "M9"],
            "SKU": [None, None],
            "SPU": [None, None],
            "销量": [10, 1],
            "销售额": [100.0, 5.0],
            "广告花费": [5.0, 0.0],
            "订单毛利润": [20.0, 1.0],
            "结算毛利润": [10.0, 0.0],
            "小类排名": ["Tool Aprons：5", None],
            "负责人": ["张三", "李四"],
            "一级分类": ["家居类", "家居类"],
        }
    )


def test_normalize_performance_maps_columns_and_signs() -> None:
    out = normalize_performance(make_performance())

    assert out.loc[0, "国家"] == "US"  # 中文站点名 -> 代码
    assert out.loc[0, "销售净毛利"] == 20.0  # 利润取「订单毛利润」, 不是结算毛利
    assert out.loc[0, "广告花费"] == -5.0  # 领星是正数支出, 统一取负
    assert out.loc[0, "销售负责人"] == "张三"
    assert out.loc[0, "品类"] == "家居类"
    assert out.loc[0, "小类排名"] == 5  # 「小类目名：排名」文本取冒号后的数字
    assert pd.isna(out.loc[1, "小类排名"])


def test_normalize_performance_unknown_site_becomes_none() -> None:
    out = normalize_performance(make_performance())

    assert pd.isna(out.loc[1, "国家"])  # 认不出的站点留空, 后续按未匹配删除


def test_normalize_performance_rejects_missing_columns() -> None:
    with pytest.raises(ValueError, match="产品表现文件缺少列"):
        normalize_performance(pd.DataFrame({"国家": ["美国"]}))


def test_performance_rows_go_through_match_chain() -> None:
    out = enrich_sales(normalize_performance(make_performance()), make_relation())

    assert len(out) == 1
    assert out.iloc[0]["销售负责人"] == "张三"
    assert out.iloc[0]["广告花费"] == -5.0


def test_normalize_dates_merges_periods_and_clears_old_rank() -> None:
    frame = pd.DataFrame(
        {
            "日期": ["2026-09-24~2026-09-30", "2026-10-01~2026-10-07", "2026-10-01~2026-10-07"],
            "小类排名": [3, 5, 6],
        }
    )
    out = normalize_dates(frame)

    assert out["日期"].unique().tolist() == ["2026-09-24~2026-10-07"]
    assert pd.isna(out.loc[0, "小类排名"])
    assert out.loc[1, "小类排名"] == 5
    assert out.loc[2, "小类排名"] == 6


def test_period_from_filename_extracts_same_month_windows() -> None:
    """月粒度导出日期列只剩月份, 但文件名带完整区间: 同月两个窗口须解析成不同周期。"""
    a = period_from_filename(
        r"D:\待整理\7\销量对比\产品表现 MSKU 月 2025.12.06-2025.12.12 全站.xlsx"
    )
    b = period_from_filename(
        r"D:\待整理\7\销量对比\产品表现 MSKU 月 2025.12.13-2025.12.19 全站.xlsx"
    )

    assert a == "2025-12-06~2025-12-12"
    assert b == "2025-12-13~2025-12-19"
    assert a != b  # 这是修复的核心: 不再塌缩成同一个 2025-12


def test_period_from_filename_cross_month_and_formats() -> None:
    """跨月窗口保留完整起止; 兼容 . / - 分隔与 ~ 区间号。"""
    assert (
        period_from_filename("产品表现 MSKU 月 2025.11.29-2025.12.05 全站.xlsx")
        == "2025-11-29~2025-12-05"
    )
    assert (
        period_from_filename("产品表现 MSKU 月 2026-12-06~2026-12-12 全站.xlsx")
        == "2026-12-06~2026-12-12"
    )


def test_period_from_filename_returns_none_without_range() -> None:
    assert period_from_filename("产品表现 MSKU 全站.xlsx") is None
    assert period_from_filename("没有日期.xlsx") is None


def test_with_period_from_filename_overrides_date_only_for_lingxing() -> None:
    """领星: 用文件名区间覆盖日期列; 积加: 保持原样回退。"""
    frame = pd.DataFrame({"日期": ["2025-12"] * 3, "小类排名": [5, 6, 7]})
    name = "产品表现 MSKU 月 2025.12.06-2025.12.12 全站.xlsx"

    out_lx, period_lx = with_period_from_filename(frame, name, LINGXING)
    assert period_lx == "2025-12-06~2025-12-12"
    assert out_lx["日期"].unique().tolist() == ["2025-12-06~2025-12-12"]
    assert frame["日期"].unique().tolist() == ["2025-12"]  # 不改动传入的 df

    out_jj, period_jj = with_period_from_filename(frame, name, JIJIA)
    assert period_jj is None
    assert out_jj["日期"].unique().tolist() == ["2025-12"]


def test_with_period_from_filename_falls_back_when_unparseable() -> None:
    """文件名解析不出来时回退原日期列, 不报错。"""
    frame = pd.DataFrame({"日期": ["2025-12"] * 2})
    out, period = with_period_from_filename(frame, "产品表现 MSKU 全站.xlsx", LINGXING)
    assert period is None
    assert out["日期"].tolist() == ["2025-12", "2025-12"]


def test_normalize_dates_single_period_is_noop() -> None:
    frame = pd.DataFrame({"日期": ["2026-10-01~2026-10-07"] * 2, "小类排名": [5, 6]})
    out = normalize_dates(frame)

    assert out["日期"].tolist() == ["2026-10-01~2026-10-07"] * 2
    assert out["小类排名"].tolist() == [5, 6]


def test_enrich_sales_keeps_only_matched_rows() -> None:
    out = enrich_sales(make_sales(), make_relation())

    assert list(out.columns) == KEEP_COLS
    assert len(out) == 1
    row = out.iloc[0]
    # 注意 SKU 不在输出契约里(匹配中间产物, 不下发), 只校验下游真正用到的列
    assert row["SPU"] == "P1"
    assert row["品类"] == "C1"
    assert row["销售负责人"] == "张三"
    assert row["组别"] == "G1"


def test_enrich_sales_rejects_missing_columns() -> None:
    with pytest.raises(ValueError, match="缺少列"):
        enrich_sales(pd.DataFrame({"国家": ["US"]}), make_relation())


def test_dump_marks_removal_reasons() -> None:
    out = dump_sales_file(make_sales(), make_relation())

    assert list(out["状态"]) == ["保留", "删除", "删除", "删除"]
    assert list(out["删除原因"]) == ["", "站点+MSKU未匹配", "运营为0", "SPU未匹配"]
