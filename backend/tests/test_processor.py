"""对比层行为快照: 输出列序、比值口径与边界值必须与重构前逐字一致。

``AUX_COLUMNS`` 是 52 列的输出契约(下游直接按列序取数), 改动它就是改需求,
所以这里完整抄一份而不是从实现里 import —— 否则实现改了测试也跟着变, 等于没测。
"""

from __future__ import annotations

import numpy as np
import pytest

from maxtech_backend.tools.sales_comparison.processor import compare
from maxtech_backend.tools.sales_comparison.schemas import SalesRow

PERIODS = {
    "当前": "2026-10-01~2026-10-07",
    "环比": "2026-09-24~2026-09-30",
    "同比": "2025-10-01~2025-10-07",
    "同比环比": "2025-09-24~2025-09-30",
}

AUX_COLUMNS = [
    "产品线_",
    "SPU_",
    "站点_",
    "运营_",
    "销量_当前周期",
    "销量_环比周期",
    "销量_同比周期",
    "销量_同比周期的环比周期",
    "销量_环比",
    "销量_同比",
    "销量_同期环比",
    "销量_环比数值变化",
    "销量_同比数值变化",
    "销额_当前周期",
    "销额_环比周期",
    "销额_同比周期",
    "销额_同比周期的环比周期",
    "销额_环比",
    "销额_同比",
    "销额_同期环比",
    "销额_环比数值变化",
    "销额_同比数值变化",
    "客单价_当前周期",
    "客单价_环比周期",
    "客单价_同比周期",
    "客单价_同比周期的环比周期",
    "客单价_环比",
    "客单价_同比",
    "客单价_同期环比",
    "广告占比_当前周期",
    "广告占比_环比周期",
    "广告占比_同比周期",
    "广告占比_同比周期的环比周期",
    "广告占比_环比数值变化",
    "广告占比_同期环比数值变化",
    "广告占比_同比数值变化",
    "小类排名_当前周期",
    "小类排名_环比周期",
    "小类排名_同比周期",
    "小类排名_同比周期的环比周期",
    "小类排名_环比排名变化",
    "小类排名_同期环比排名变化",
    "小类排名_同比排名变化",
    "利润_当前周期",
    "利润_环比周期",
    "利润_同比周期",
    "利润_同比周期的环比周期",
    "利润_环比",
    "利润_同比",
    "利润_同期环比",
    "利润_环比数值变化",
    "利润_同比数值变化",
]

FOCUS_H_COLUMNS = 42  # 重点关注_环比 的固定列数
FOCUS_T_COLUMNS = 30  # 重点关注_同比 的固定列数


def make_row(
    period: str,
    spu: str,
    group: str,
    *,
    qty: float,
    amount: float,
    ads: float,
    profit: float,
    rank: int,
    site: str = "US",
    owner: str = "张三",
    line: str = "C1",
) -> SalesRow:
    return SalesRow(
        日期=PERIODS[period],
        国家=site,
        SPU=spu,
        销量=qty,
        销售额=amount,
        广告花费=ads,
        销售净毛利=profit,
        小类排名=rank,
        销售负责人=owner,
        品类=line,
        组别=group,
    )


@pytest.fixture()
def rows() -> list[SalesRow]:
    """深圳组 4 个 SPU + 其他组 1 个 SPU:

    - A: 销量/销额/利润三项同时大跌 → 两个「重点关注」判据都命中
    - D: 轻微下滑, 作为 A 的同组对照, 用来拉低组内均值
    - C: 全零, 覆盖 0/0 与除零分支
    - E: 增长且利润分母为负, 覆盖利润专用比值的取反分支
    """
    rows: list[SalesRow] = []
    for spu, group, data in (
        (
            "SPU-A",
            "深圳",
            (
                ("当前", 10, 10, -1, 2, 5),
                ("环比", 60, 200, -20, 200, 3),
                ("同比", 5, 50, -5, 10, 8),
                ("同比环比", 8, 80, -8, 15, 9),
            ),
        ),
        (
            "SPU-D",
            "深圳",
            (
                ("当前", 100, 100, -10, 20, 6),
                ("环比", 120, 120, -12, 40, 7),
                ("同比", 90, 90, -9, 18, 8),
                ("同比环比", 95, 95, -10, 19, 9),
            ),
        ),
        (
            "SPU-C",
            "深圳",
            tuple((period, 0, 0, 0, 0, 0) for period in PERIODS),
        ),
        (
            "SPU-E",
            "深圳",
            (
                ("当前", 50, 500, -50, 20, 8),
                ("环比", 40, 400, -40, -40, 9),
                ("同比", 45, 450, -45, 18, 8),
                ("同比环比", 44, 440, -44, 17, 8),
            ),
        ),
        (
            "SPU-B",
            "其他",
            (
                ("当前", 30, 300, -30, 60, 10),
                ("环比", 20, 200, -20, 40, 12),
                ("同比", 25, 250, -25, 50, 11),
                ("同比环比", 24, 240, -24, 48, 13),
            ),
        ),
    ):
        for period, qty, amount, ads, profit, rank in data:
            rows.append(
                make_row(
                    period, spu, group, qty=qty, amount=amount, ads=ads, profit=profit, rank=rank
                )
            )
    return rows


def test_sheet_names_and_order(rows: list[SalesRow]) -> None:
    result = compare(rows)
    assert list(result) == [
        "深圳-重点关注_环比",
        "深圳-重点关注_同比",
        "深圳-辅助表",
        "其他-重点关注_环比",
        "其他-重点关注_同比",
        "其他-辅助表",
    ]


def test_aux_columns_are_frozen(rows: list[SalesRow]) -> None:
    result = compare(rows)
    for group in ("深圳", "其他"):
        assert list(result[f"{group}-辅助表"].columns) == AUX_COLUMNS
    assert len(result["深圳-辅助表"]) == 4
    assert len(result["其他-辅助表"]) == 1


def test_focus_sheet_column_counts(rows: list[SalesRow]) -> None:
    result = compare(rows)
    assert len(result["深圳-重点关注_环比"].columns) == FOCUS_H_COLUMNS
    assert len(result["深圳-重点关注_同比"].columns) == FOCUS_T_COLUMNS
    assert result["深圳-重点关注_环比"].columns[0] == "产品线_"
    assert result["深圳-重点关注_环比"].columns[-1] == "利润_同期环比"
    assert result["深圳-重点关注_同比"].columns[0] == "产品线_"
    assert result["深圳-重点关注_同比"].columns[-1] == "利润_同比"


def test_ratio_values(rows: list[SalesRow]) -> None:
    aux = compare(rows)["深圳-辅助表"].set_index("SPU_")
    a = aux.loc["SPU-A"]
    e = aux.loc["SPU-E"]

    # 比值列统一 round(3), 断言按同一精度写
    assert a["销量_环比"] == pytest.approx(round((10 - 60) / 60, 3))
    assert a["销量_环比数值变化"] == -50
    assert a["销额_环比"] == pytest.approx(round((10 - 200) / 200, 3))
    assert a["销额_同比"] == pytest.approx(round((10 - 50) / 50, 3))
    assert a["利润_环比"] == pytest.approx(round((2 - 200) / 200, 3))
    assert a["利润_同比"] == pytest.approx(round((2 - 10) / 10, 3))
    assert a["利润_同期环比"] == pytest.approx(round((10 - 15) / 15, 3))
    assert a["客单价_当前周期"] == pytest.approx(1.0)
    assert a["广告占比_当前周期"] == pytest.approx(0.1)
    assert a["小类排名_环比排名变化"] == -2

    # 利润专用口径: 分母为负时取相反数 → -(20 - (-40)) / (-40) = 1.5
    assert e["利润_环比"] == pytest.approx(1.5)


def test_zero_division_branches(rows: list[SalesRow]) -> None:
    aux = compare(rows)["深圳-辅助表"].set_index("SPU_")
    c = aux.loc["SPU-C"]

    assert c["销量_环比"] == 0.0  # 0/0 → 0, 不是 1
    assert c["销额_环比"] == 0.0
    assert c["利润_环比"] == 0.0
    assert c["客单价_当前周期"] == 0.0  # 0/0 客单价先 NaN 再 fillna(0)
    assert c["广告占比_当前周期"] == 0.0


def test_amount_with_no_qty_keeps_price_finite() -> None:
    """销额 > 0 而销量 = 0(退款/赠品)时, 客单价必须收敛成 0, 不能是 inf。

    这是唯一能挡住「整份销量对比任务失败」的用例: inf 不是 NaN, 老的 fillna(0) 清不掉,
    一路带到 xlsxwriter 会抛 TypeError, 任务报 E_INTERNAL 且没有任何产物。
    """
    rows = [
        make_row(p, "SPU-Z", "深圳", qty=0, amount=100.0, ads=10.0, profit=5.0, rank=10)
        for p in PERIODS
    ]
    # 对比层要求「其他」组也非空, 否则该组直接抛 ValueError
    rows += [
        make_row(p, "SPU-Y", "其他", qty=1, amount=10.0, ads=1.0, profit=1.0, rank=20)
        for p in PERIODS
    ]
    aux = compare(rows)["深圳-辅助表"].set_index("SPU_")
    z = aux.loc["SPU-Z"]

    for period in ("当前周期", "环比周期", "同比周期", "同比周期的环比周期"):
        assert z[f"客单价_{period}"] == 0.0
    assert np.isfinite(aux["客单价_当前周期"].to_numpy(dtype=float)).all()


def test_focus_flags(rows: list[SalesRow]) -> None:
    focus_h = compare(rows)["深圳-重点关注_环比"].set_index("SPU_")
    assert focus_h.loc["SPU-A", "判断_销额下降重点关注"] == "重点关注"
    assert focus_h.loc["SPU-A", "判断_利润下降重点关注"] == "重点关注"
    # 增长的行落在表尾, 判断列留空
    assert focus_h.loc["SPU-C", "判断_销额下降重点关注"] == ""


def test_requires_exactly_four_periods() -> None:
    three = [
        make_row(period, "SPU-A", "深圳", qty=1, amount=1, ads=0, profit=1, rank=1)
        for period in ("当前", "环比", "同比")
    ]
    with pytest.raises(ValueError, match="恰好 4 个"):
        compare(three)


def test_empty_rows_rejected() -> None:
    with pytest.raises(ValueError, match="没有可对比"):
        compare([])


def test_aggregate_min_rank_and_text_join() -> None:
    """分组聚合口径: 小类排名取组内最小正值(全零为 0), 负责人/品类去重保序拼接。"""
    import pandas as pd

    from maxtech_backend.tools.sales_comparison.processor import _aggregate

    frame = pd.DataFrame(
        {
            "日期": ["2026-10-01~2026-10-07"] * 4,
            "国家": ["US"] * 4,
            "SPU": ["P1"] * 4,
            "销量": [1.0, 2.0, 3.0, 4.0],
            "销售额": [10.0, 20.0, 30.0, 40.0],
            "广告花费": [-1.0, -2.0, -3.0, -4.0],
            "销售净毛利": [1.0, 2.0, 3.0, 4.0],
            "小类排名": [0, 7, 3, 0],
            "销售负责人": ["张三", "李四", "张三", "-"],
            "品类": ["C1", "C2", "C1", None],
        }
    )
    agg = _aggregate(frame).set_index("SPU").loc["P1"]
    assert agg["小类排名"] == 3
    assert agg["销售负责人"] == "张三, 李四"
    # NaN 在旧口径里也算"有值"(unique() 后 str(nan)="nan"), 这里保持同一输出
    assert agg["品类"] == "C1, C2, nan"
    assert agg["销量"] == 10.0

    zero_rank = frame.assign(小类排名=0, 销售负责人="-", 品类=None)
    agg_zero = _aggregate(zero_rank).set_index("SPU").loc["P1"]
    assert agg_zero["小类排名"] == 0
    assert agg_zero["销售负责人"] == ""
    assert agg_zero["品类"] == ""  # 整列 None(不是 NaN)时按"没有值"处理
