"""relation_table 清洗层 / 归一 / 汇总层单测。

锁定的是**规则本身**(清洗规则、分组优先级、汇总主键/整行优先/回查与输出列),
不是某次运行的具体数据: 换一批源表, 这些断言仍应成立。
"""

from __future__ import annotations

import pandas as pd
import pytest

from maxtech_backend.tools.relation_table.cleaning import clean
from maxtech_backend.tools.relation_table.constants import (
    DATA_COLS,
    DETAIL_COLS,
    INVENTORY_HEALTH_MAP,
    LISTING_MAP,
    SUMMARY_OUT_COLS,
)
from maxtech_backend.tools.relation_table.detail import build_detail
from maxtech_backend.tools.relation_table.sources.common import Source, to_target
from maxtech_backend.tools.relation_table.sources.inventory_health import (
    _prepare as prepare_inventory_health,
)
from maxtech_backend.tools.relation_table.summary import build_summary


def _detail(rows: list[dict]) -> pd.DataFrame:
    """补齐 DATA_COLS 里没给的列: clean()/build_summary() 会遍历全部数据列。"""
    full = [{col: "" for col in DATA_COLS} | row for row in rows]
    if not full:
        return pd.DataFrame(columns=["分组", *DATA_COLS])
    return pd.DataFrame(full)


# ------------------------------------------------------------------ 清洗层
def test_clean_strips_site_brackets_and_unmatched() -> None:
    frame = _detail(
        [
            {"店铺": "T-US", "站点": "US(美)", "MSKU": "m1"},
            {"店铺": "T-US", "站点": "未匹配站点", "MSKU": "m2"},
            {"店铺": "T-US", "站点": "  UK  ", "MSKU": "m3"},
        ]
    )
    out = clean(frame)
    assert list(out["站点"]) == ["US", "", "UK"]


def test_clean_blanks_placeholder_only_when_exact() -> None:
    frame = _detail(
        [
            {"MSKU": "m1", "ASIN": "-", "品牌": "-", "品类": "A-B"},
            {"MSKU": "m2", "ASIN": " - ", "品牌": "正常"},
        ]
    )
    out = clean(frame)
    assert list(out["ASIN"]) == ["", ""]
    assert list(out["品牌"]) == ["", "正常"]
    assert out.loc[0, "品类"] == "A-B"  # 含 "-" 但不等于占位符, 不动


def test_clean_strips_shop_and_msku_edges_but_keeps_inner_spaces() -> None:
    frame = _detail(
        [
            {"店铺": " T-CA ", "MSKU": "DT-GBX01-S-Black\xa0"},
            {"店铺": "T-US", "MSKU": " with space inside "},
        ]
    )
    out = clean(frame)
    # NBSP 也要去掉, 否则同一个 MSKU 会被当成两条、组合键也和明细列对不上
    assert list(out["店铺"]) == ["T-CA", "T-US"]
    assert list(out["MSKU"]) == ["DT-GBX01-S-Black", "with space inside"]


def test_clean_drops_total_rows_and_empty_msku_but_keeps_empty_sku() -> None:
    frame = _detail(
        [
            {"MSKU": "m1", "SKU": "s1"},
            {"MSKU": "合计"},
            {"MSKU": " 总计 "},
            {"MSKU": ""},
            {"MSKU": "   "},
            {"MSKU": "m2", "SKU": ""},
        ]
    )
    out = clean(frame)
    assert list(out["MSKU"]) == ["m1", "m2"]
    assert list(out["SKU"]) == ["s1", ""]


# ------------------------------------------------------------------ 归一结构
def test_to_target_outputs_group_and_source_without_erp() -> None:
    source = Source(
        name="库存状况报告",
        channel="领星",
        patterns=("fba_inventory*",),
        mapping=INVENTORY_HEALTH_MAP,
    )
    frame = pd.DataFrame(
        {
            "店铺": ["AME-US"],
            "站点": ["US"],
            "asin": ["A1"],
            "sku": ["m1"],
        }
    )
    out = to_target(frame, source, "fba_inventory US 2026-11-30.xlsx")

    assert list(out.columns) == ["分组", "来源", *DATA_COLS]
    assert out.iloc[0]["分组"] == "库存状况报告"  # 分组 = sheet 名
    assert out.iloc[0]["来源"] == "fba_inventory US 2026-11-30.xlsx"
    assert out.iloc[0]["ASIN"] == "A1"
    assert out.iloc[0]["MSKU"] == "m1"


def test_listing_mapping_extracts_spu_and_category() -> None:
    """Listing 原始表有 SPU/分类, 不能留空(2026-12-01 用户反馈结果里没有 SPU)。"""
    from maxtech_backend.tools.relation_table.sources.listing import _prepare as prepare_listing

    source = Source(name="Listing", channel="领星", patterns=("Listing*",), mapping=LISTING_MAP)
    frame = pd.DataFrame(
        {
            "店铺": ["ProCase-US"],
            "国家": ["美国"],
            "ASIN": ["B0CXXXX1"],
            "MSKU": ["PC-IP15-BK"],
            "SKU": ["PC-IP15-BK"],
            "SPU": ["SPU-IP15"],
            "分类": ["3C03-保护膜"],
            "亚马逊品牌": ["ProCase"],
        }
    )
    out = to_target(prepare_listing(frame), source, "Listing1.xlsx")

    assert out.iloc[0]["SPU"] == "SPU-IP15"
    assert out.iloc[0]["品类"] == "3C03-保护膜"  # 品类←分类
    assert out.iloc[0]["品牌"] == "ProCase"
    assert out.iloc[0]["站点"] == "US"  # 国家 中文→代码


# ------------------------------------------------------------------ 明细输出形态
def test_build_detail_puts_pair_columns_first() -> None:
    frame = _detail(
        [
            {"店铺": "CB-AE", "站点": "AE", "MSKU": "CB-JOTO-007-Black.nl", "ASIN": "B00"},
            {"店铺": "CB-AE", "站点": "", "MSKU": "m2"},
            {"店铺": "", "站点": "US", "MSKU": "m3"},
        ]
    ).assign(来源="fba_inventory AE 2026-11-30.xlsx")

    out = build_detail(frame)

    assert list(out.columns) == list(DETAIL_COLS)
    assert list(out.columns[:2]) == ["店铺&MSKU", "站点&MSKU"]  # 在「来源」之前
    assert out.loc[0, "店铺&MSKU"] == "CB-AE|CB-JOTO-007-Black.nl"
    assert out.loc[0, "站点&MSKU"] == "AE|CB-JOTO-007-Black.nl"
    assert out.loc[1, "店铺&MSKU"] == "CB-AE|m2"
    assert out.loc[1, "站点&MSKU"] == ""  # 站点为空 -> 整列留空
    assert out.loc[2, "店铺&MSKU"] == ""  # 店铺为空 -> 整列留空
    assert out.loc[2, "站点&MSKU"] == "US|m3"


# ------------------------------------------------------------------ 汇总层: 输出形态
def test_summary_outputs_pair_columns_and_eight_data_columns() -> None:
    all_df = _detail(
        [{"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "Listing"}]
    )
    summary, report = build_summary(all_df)

    assert list(summary.columns) == list(SUMMARY_OUT_COLS)
    assert list(summary.columns) == [
        "店铺&MSKU",
        "站点&MSKU",
        "店铺",
        "站点",
        "ASIN",
        "MSKU",
        "SKU",
        "SPU",
        "品类",
        "品牌",
    ]
    assert summary.iloc[0]["店铺&MSKU"] == "T-US|m1"
    assert summary.iloc[0]["站点&MSKU"] == "US|m1"
    assert len(summary) == 1  # 主键 店铺+站点+MSKU 唯一
    assert "主键数 1" in report


def test_summary_keeps_rows_without_asin() -> None:
    all_df = _detail([{"店铺": "T-US", "站点": "US", "MSKU": "m1", "SKU": "S1", "分组": "Listing"}])
    summary, _ = build_summary(all_df)
    assert len(summary) == 1  # 没有 ASIN 也要保留, 否则会丢 MSKU
    assert summary.iloc[0]["ASIN"] == ""


def test_summary_dedupes_same_msku_across_groups() -> None:
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "Listing"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "销量统计"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "产品表现"},
        ]
    )
    summary, _ = build_summary(all_df)
    assert len(summary) == 1


# ------------------------------------------------------------------ 汇总层: 取值优先级
def test_summary_priority_follows_group_order_not_input_order() -> None:
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A9", "分组": "库存状况报告"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "Listing"},
        ]
    )
    summary, _ = build_summary(all_df)
    assert summary.iloc[0]["ASIN"] == "A1"


def test_summary_takes_whole_row_from_first_complete_group() -> None:
    """完整行(店铺/站点/ASIN/MSKU 齐全)整行采用,几个补充列来自同一个分组。"""
    all_df = _detail(
        [
            {
                "店铺": "T-US",
                "站点": "US",
                "MSKU": "m1",
                "ASIN": "A1",
                "SKU": "S-L",
                "SPU": "P-L",
                "品类": "C-L",
                "品牌": "B-L",
                "分组": "Listing",
            },
            {
                "店铺": "T-US",
                "站点": "US",
                "MSKU": "m1",
                "ASIN": "A2",
                "SKU": "S-P",
                "分组": "产品表现",
            },
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary.iloc[0]
    assert row["ASIN"] == "A1"
    assert (row["SKU"], row["SPU"], row["品类"], row["品牌"]) == ("S-L", "P-L", "C-L", "B-L")


def test_summary_fills_blank_asin_from_lower_priority_group() -> None:
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "", "分组": "Listing"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A2", "分组": "产品表现"},
        ]
    )
    summary, _ = build_summary(all_df)
    assert summary.iloc[0]["ASIN"] == "A2"


def test_summary_falls_back_to_column_wise_without_complete_row() -> None:
    """没有完整行(ASIN 都空)时, 每个补充列各自按分组优先级取第一个非空值。"""
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "SKU": "S1", "分组": "Listing"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "SPU": "P1", "分组": "产品表现"},
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary.iloc[0]
    assert row["ASIN"] == ""
    assert row["SKU"] == "S1"
    assert row["SPU"] == "P1"


# ------------------------------------------------------------------ 汇总层: 回查补空
def test_summary_looks_up_asin_by_shop_and_msku_first() -> None:
    """ASIN 先按 (店铺,MSKU) 回查: 同店铺同 MSKU 的其他站点行可以补过来。"""
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "JP", "MSKU": "m1", "分组": "产品表现"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A9", "分组": "Listing"},
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[(summary["店铺"] == "T-US") & (summary["站点"] == "JP")].iloc[0]
    assert row["ASIN"] == "A9"


def test_summary_looks_up_asin_by_site_and_msku_when_shop_differs() -> None:
    """(店铺,MSKU) 查不到时再按 (站点,MSKU) 回查。"""
    all_df = _detail(
        [
            {"店铺": "T-CA", "站点": "US", "MSKU": "m1", "分组": "产品表现"},
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A9", "分组": "Listing"},
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[summary["店铺"] == "T-CA"].iloc[0]
    assert row["ASIN"] == "A9"


def test_summary_looks_up_sku_by_site_and_msku() -> None:
    all_df = _detail(
        [
            {"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "Listing"},
            {"店铺": "T-CA", "站点": "US", "MSKU": "m1", "SKU": "S1", "分组": "产品表现"},
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[summary["店铺"] == "T-US"].iloc[0]
    assert row["SKU"] == "S1"


def test_summary_looks_up_spu_by_sku() -> None:
    all_df = _detail(
        [
            {
                "店铺": "T-US",
                "站点": "US",
                "MSKU": "m1",
                "ASIN": "A1",
                "SKU": "S1",
                "分组": "Listing",
            },
            {
                "店铺": "T-US",
                "站点": "JP",
                "MSKU": "m2",
                "SKU": "S1",
                "SPU": "P1",
                "分组": "产品表现",
            },
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[summary["MSKU"] == "m1"].iloc[0]
    assert row["SPU"] == "P1"


def test_summary_looks_up_category_and_brand_by_sku_before_spu() -> None:
    """品类/品牌 先按 SKU 回查, 再按 SPU。"""
    all_df = _detail(
        [
            {
                "店铺": "T-US",
                "站点": "US",
                "MSKU": "m1",
                "ASIN": "A1",
                "SKU": "S1",
                "SPU": "P9",
                "分组": "Listing",
            },
            {
                "店铺": "T-US",
                "站点": "JP",
                "MSKU": "m2",
                "SKU": "S1",
                "品类": "C-SKU",
                "品牌": "B-SKU",
                "分组": "产品表现",
            },
            {
                "店铺": "T-US",
                "站点": "CA",
                "MSKU": "m3",
                "SPU": "P9",
                "品类": "C-SPU",
                "品牌": "B-SPU",
                "分组": "产品表现",
            },
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[summary["MSKU"] == "m1"].iloc[0]
    assert (row["品类"], row["品牌"]) == ("C-SKU", "B-SKU")


def test_summary_does_not_lookup_through_empty_key() -> None:
    """回查键为空时不建索引, 否则会串到别的 MSKU 的字段。"""
    all_df = _detail(
        [
            {"店铺": "", "站点": "", "MSKU": "m1", "ASIN": "", "SKU": "", "分组": "库存状况报告"},
            {
                "店铺": "T-US",
                "站点": "US",
                "MSKU": "m2",
                "ASIN": "A9",
                "SKU": "",
                "分组": "Listing",
            },
        ]
    )
    summary, _ = build_summary(all_df)
    row = summary[summary["MSKU"] == "m1"].iloc[0]
    assert row["ASIN"] == ""
    assert row["SKU"] == ""


# ------------------------------------------------------------------ 库存状况报告来源
def test_inventory_health_channel_is_leadstar() -> None:
    from maxtech_backend.tools.relation_table.sources.inventory_health import SOURCE

    # 亚马逊原报告合并产物业务上归领星组,不再靠展示层覆盖
    assert SOURCE.channel == "领星"


def test_inventory_health_prepare_parses_shop_and_site() -> None:
    frame = pd.DataFrame(
        {
            "文件名": [
                "AME-US-NA_库存状况报告_FBA Inventory Health Report_2026-10-28 00_00_00_"
                "2026-11-26 23_59_59_1_2.txt",
                "LOL-JP-JP_库存状况报告_FBA Inventory Health Report_2026-10-28 00_00_00_"
                "2026-11-26 23_59_59_1_2.txt",
            ],
            "sku": ["S1", "S2"],
            "asin": ["A1", "A2"],
        }
    )
    out = prepare_inventory_health(frame)
    assert list(out["店铺"]) == ["AME-US", "LOL-JP"]
    assert list(out["站点"]) == ["US", "JP"]
    assert list(out["sku"]) == ["S1", "S2"]  # 原列不动


def test_inventory_health_prepare_requires_filename_column() -> None:
    with pytest.raises(ValueError, match="缺少列:文件名"):
        prepare_inventory_health(pd.DataFrame({"sku": ["s"], "asin": ["a"]}))


# ------------------------------------------------------------------ 编排层
def test_pipeline_run_writes_summary_first_and_reports_source_rows(monkeypatch, tmp_path) -> None:
    """锁定产出契约: MSKU汇总 在前 + 「各来源」行必须是 list(曾把分组字典传进来炸过)。"""
    from maxtech_backend.tools.relation_table import pipeline

    frame = _detail(
        [{"店铺": "T-US", "站点": "US", "MSKU": "m1", "ASIN": "A1", "分组": "Listing"}]
    ).assign(来源="Listing.xlsx")

    def fake_load(found, on_event=None):
        if on_event is not None:
            on_event(
                {
                    "phase": "source",
                    "channel": "领星",
                    "name": "Listing",
                    "raw_rows": 1,
                    "kept_rows": 1,
                    "elapsed_sec": 0.1,
                }
            )
        return {"Listing": frame}

    monkeypatch.setattr(pipeline, "locate", lambda *args, **kwargs: [])
    monkeypatch.setattr(pipeline, "load", fake_load)

    captured: dict = {}

    class _Stage:
        def detail(self, *args, **kwargs) -> None: ...
        def progress(self, *args, **kwargs) -> None: ...
        def done(self, *args, **kwargs) -> None: ...

    class _Ctx:
        inputs = {"input_dir": str(tmp_path)}
        options: dict = {}

        def log(self, *args, **kwargs) -> None: ...
        def warn(self, *args, **kwargs) -> None: ...

        def stage(self, name: str) -> _Stage:
            return _Stage()

        def write_artifact(self, sheets, *, filename, description="") -> None:
            captured["sheets"] = sheets

        def set_summary(self, **kv) -> None:
            captured["summary"] = kv

        def add_summary_group(self, label, rows) -> None:
            captured["group"] = (label, rows)

    pipeline.run(_Ctx())

    assert list(captured["sheets"]) == ["MSKU汇总", "Listing"]  # 最终结果在第一张
    assert list(captured["sheets"]["MSKU汇总"].columns) == list(SUMMARY_OUT_COLS)
    assert list(captured["sheets"]["Listing"].columns) == list(DETAIL_COLS)
    assert captured["summary"]["MSKU主键数"] == 1
    assert captured["group"][0] == "各来源"
    assert captured["group"][1] == [
        {"来源": "领星/Listing", "读取行数": 1, "去重后": 1, "耗时秒": 0.1}
    ]
