"""销量对比的业务逻辑层: 只认 list[SalesRow],不关心数据来自 Excel 还是 API。

4 周期透视、环比/同比/同期环比、客单价/广告占比、重点关注判定、深圳/其他分组
全部收在这里; 不 import Excel 工具、不碰文件路径(即例子里 processor.py 的角色)。
由原 core.py 对比层原样迁移,业务规则保持一致。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from maxtech_backend.tools.sales_comparison.schemas import SalesRow, frame_from_rows

GROUP_COLS: tuple[str, ...] = ("日期", "国家", "SPU")  # 对比层分组键
_SUM_COLS: tuple[str, ...] = ("销量", "销售额", "广告花费", "销售净毛利")
_CONCAT_COLS: tuple[str, ...] = ("销售负责人", "品类")
_PIVOT_INDEX: tuple[str, ...] = ("站点", "SPU", "产品线")  # 透视表行索引(站点/SPU/产品线)
_PIVOT_VALUES: tuple[str, ...] = ("销量", "销额", "广告占比", "利润", "小类排名")
PERIODS: tuple[str, ...] = ("当前周期", "环比周期", "同比周期", "同比周期的环比周期")
RESULT_SHEETS: tuple[str, ...] = ("重点关注_环比", "重点关注_同比", "辅助表")
GROUP_SHENZHEN = "深圳"  # 深圳组别名,单独出一份结果
GROUP_OTHER = "其他"  # 除深圳外的其余组别(含组别为空的行)


def _is_concat_value(value: object) -> bool:
    """拼接口径: 空值、``-`` 不参与, 其余转 ``str``(与原逐组 ``unique()`` 的过滤一致)。"""
    return bool(value) and str(value) != "-"


def _concat_by_group(data: pd.DataFrame, column: str) -> pd.Series:
    """按分组键去重保序后拼接文本,返回值以 ``日期+国家+SPU`` 为索引。

    先全局去重再逐组 join: 组内顺序仍是首次出现顺序(与 ``series.unique()`` 一致),
    但每组的 Python 调用从「遍历整列」降到「遍历唯一值」。
    """
    keys = list(GROUP_COLS)
    keep = data[column].map(_is_concat_value)
    rows = data.loc[keep, [*keys, column]].copy()
    rows[column] = rows[column].map(str)
    rows = rows.drop_duplicates(subset=[*keys, column], keep="first")
    return rows.groupby(keys, sort=True, dropna=True)[column].agg(", ".join)


def _aggregate(data: pd.DataFrame) -> pd.DataFrame:
    """按 日期+国家+SPU 分组: 求和 / 小类排名取最小正值 / 负责人与品类拼接。

    数值列走向量化 sum;两个文本列走「先去重再拼接」, 避免 pandas 因混入 Python
    聚合函数而把全部聚合都降级成逐组调用(33k 组时这是十几秒的开销)。
    """
    keys = list(GROUP_COLS)
    agg = data.groupby(keys, as_index=False, sort=True)[list(_SUM_COLS)].sum()

    rank_min = (
        data.assign(小类排名=data["小类排名"].where(data["小类排名"] > 0))
        .groupby(keys, sort=True, dropna=True)["小类排名"]
        .min()
    )
    index = pd.MultiIndex.from_frame(agg[keys])
    agg["小类排名"] = rank_min.reindex(index).fillna(0).astype(int).to_numpy()
    for column in _CONCAT_COLS:
        agg[column] = _concat_by_group(data, column).reindex(index).fillna("").to_numpy()
    return agg


def _ratio(molecule: pd.Series, denominator: pd.Series, *, profit: bool = False) -> pd.Series:
    """通用环比/同比比值: 0/0→0.0, 分母 0→1.0, 其余 (分子-分母)/分母。

    ``profit=True`` 是利润专用口径: 分母为负时取相反数, 让「亏得更多」仍然显示为下降。
    """
    out = pd.Series(1.0, index=molecule.index)
    both_zero = (molecule == 0) & (denominator == 0)
    out[both_zero] = 0.0
    nonzero = denominator != 0
    values = (molecule[nonzero] - denominator[nonzero]) / denominator[nonzero]
    if profit:
        negative = denominator[nonzero] < 0
        values[negative] = -values[negative]
    out[nonzero] = values
    return out


def build_comparison(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """对清洗后的明细表执行 4 周期销量对比,返回 3 个 sheet 的数据。

    :raises ValueError: 分类(日期)列不是恰好 4 个唯一值时
    """
    data = df.copy()

    # 3.1 小类排名清洗
    data["小类排名"] = data["小类排名"].fillna("-").replace("-", "0").astype(int)

    # 3.2 分组聚合
    agg = _aggregate(data)
    agg = agg.rename(
        columns={
            "日期": "分类",
            "国家": "站点",
            "销售额": "销额",
            "销售净毛利": "利润",
            "销售负责人": "运营",
            "品类": "产品线",
        }
    )

    # 3.3 构建周期(降序映射 4 个周期)
    periods = sorted(agg["分类"].unique(), reverse=True)
    if len(periods) != 4:
        raise ValueError(f"分类(日期)应恰好 4 个唯一值,实际 {len(periods)} 个:{periods}")
    agg["分类"] = agg["分类"].replace(dict(zip(periods, PERIODS, strict=True)))

    # 3.4 广告占比 + 清理
    agg["广告占比"] = np.where(agg["销额"] != 0, round(-agg["广告花费"] / agg["销额"], 3), 0)
    agg = agg.drop(columns="广告花费")
    agg = agg[agg["SPU"] != "-"]

    # 3.5 构建索引(当前周期的 站点+SPU+产品线 -> 运营)
    idx = agg.loc[agg["分类"] == PERIODS[0], ["站点", "运营", "SPU", "产品线"]].set_index(
        ["站点", "SPU", "产品线"]
    )

    # 3.6 透视 + 回填 + 多级列转单级
    # 用 groupby+unstack 而不是 pivot_table: 后者在 33k 行 5 指标上要 5 秒(内部多建一层
    # MultiIndex 并逐列重排), 这里 0.02 秒; 列顺序由下面的 ``reindex`` 统一, 值完全等价。
    transposed = (
        agg.groupby([*_PIVOT_INDEX, "分类"], sort=True)[list(_PIVOT_VALUES)].sum().unstack("分类")
    )
    filtered = transposed.reindex(idx.index)
    filtered["运营"] = idx["运营"]
    filtered = filtered.fillna(0)

    new_df = filtered.reset_index()
    new_df.columns = ["_".join(map(str, col)) for col in new_df.columns]

    # 4.1 计算辅助表各指标
    for period in PERIODS:
        # 销量 0 而销额 > 0(退款/赠品/销量列缺失)时, 直接相除会得到 inf;
        # inf 不算 NaN, 后面 fillna 清不掉, 写到 xlsx 会让整个任务失败。分母先掩成 NaN 再补 0。
        qty = new_df[f"销量_{period}"].replace(0, np.nan)
        new_df[f"客单价_{period}"] = (
            (new_df[f"销额_{period}"] / qty).round(2).fillna(0).astype(float)
        )

    new_df["客单价_环比"] = (
        _ratio(new_df["客单价_当前周期"], new_df["客单价_环比周期"]).round(3).astype(float)
    )
    new_df["客单价_同期环比"] = (
        _ratio(new_df["客单价_同比周期"], new_df["客单价_同比周期的环比周期"])
        .round(3)
        .astype(float)
    )
    new_df["客单价_同比"] = (
        _ratio(new_df["客单价_当前周期"], new_df["客单价_同比周期"]).round(3).astype(float)
    )

    new_df["销量_环比"] = (
        _ratio(new_df["销量_当前周期"], new_df["销量_环比周期"]).round(3).astype(float)
    )
    new_df["销量_同期环比"] = (
        _ratio(new_df["销量_同比周期"], new_df["销量_同比周期的环比周期"]).round(3).astype(float)
    )
    new_df["销量_同比"] = (
        _ratio(new_df["销量_当前周期"], new_df["销量_同比周期"]).round(3).astype(float)
    )
    new_df["销量_环比数值变化"] = (
        (new_df["销量_当前周期"] - new_df["销量_环比周期"]).fillna(0).round(0).astype(int)
    )
    new_df["销量_同比数值变化"] = (
        (new_df["销量_当前周期"] - new_df["销量_同比周期"]).fillna(0).round(0).astype(int)
    )

    new_df["销额_环比"] = (
        _ratio(new_df["销额_当前周期"], new_df["销额_环比周期"]).round(3).astype(float)
    )
    new_df["销额_同期环比"] = (
        _ratio(new_df["销额_同比周期"], new_df["销额_同比周期的环比周期"]).round(3).astype(float)
    )
    new_df["销额_同比"] = (
        _ratio(new_df["销额_当前周期"], new_df["销额_同比周期"]).round(3).astype(float)
    )
    new_df["销额_环比数值变化"] = (
        (new_df["销额_当前周期"] - new_df["销额_环比周期"]).fillna(0).round(0).astype(int)
    )
    new_df["销额_同比数值变化"] = (
        (new_df["销额_当前周期"] - new_df["销额_同比周期"]).fillna(0).round(0).astype(int)
    )

    new_df["小类排名_环比排名变化"] = (
        (new_df["小类排名_环比周期"] - new_df["小类排名_当前周期"]).fillna(0).round(0).astype(int)
    )
    new_df["小类排名_同比排名变化"] = (
        (new_df["小类排名_同比周期"] - new_df["小类排名_当前周期"]).fillna(0).round(0).astype(int)
    )
    new_df["小类排名_同期环比排名变化"] = (
        (new_df["小类排名_同比周期的环比周期"] - new_df["小类排名_同比周期"])
        .fillna(0)
        .round(0)
        .astype(int)
    )

    new_df["广告占比_环比数值变化"] = (
        (new_df["广告占比_当前周期"] - new_df["广告占比_环比周期"]).fillna(0).round(3).astype(float)
    )
    new_df["广告占比_同比数值变化"] = (
        (new_df["广告占比_当前周期"] - new_df["广告占比_同比周期"]).fillna(0).round(3).astype(float)
    )
    new_df["广告占比_同期环比数值变化"] = (
        (new_df["广告占比_同比周期"] - new_df["广告占比_同比周期的环比周期"])
        .fillna(0)
        .round(3)
        .astype(float)
    )

    new_df["利润_环比数值变化"] = (
        (new_df["利润_当前周期"] - new_df["利润_环比周期"]).fillna(0).round(0).astype(int)
    )
    new_df["利润_同比数值变化"] = (
        (new_df["利润_当前周期"] - new_df["利润_同比周期"]).fillna(0).round(0).astype(int)
    )
    new_df["利润_环比"] = (
        _ratio(new_df["利润_当前周期"], new_df["利润_环比周期"], profit=True).round(3).astype(float)
    )
    new_df["利润_同比"] = (
        _ratio(new_df["利润_当前周期"], new_df["利润_同比周期"], profit=True).round(3).astype(float)
    )
    new_df["利润_同期环比"] = (
        _ratio(new_df["利润_同比周期"], new_df["利润_同比周期的环比周期"], profit=True)
        .round(3)
        .astype(float)
    )

    # 列重排
    aux = new_df.reindex(columns=_aux_columns())

    return {
        "重点关注_环比": _build_focus(new_df, _FOCUS_H),
        "重点关注_同比": _build_focus(new_df, _FOCUS_T),
        "辅助表": aux,
    }


@dataclass(frozen=True)
class _FocusSpec:
    """「重点关注」表的差异项: 环比/同比只差列名, 以及环比多一步销量降幅判据。"""

    change: str  # 销额变化列
    ratio: str  # 销额比值列
    amount_judge: str
    amount_focus: str
    profit_change: str
    profit_ratio: str
    profit_judge: str
    profit_focus: str
    selected: list[str]
    quantity_change: str | None = None  # 环比表独有
    quantity_judge: str | None = None
    quantity_judge_dup: str | None = None


_FOCUS_H_SELECTED = [
    "产品线_",
    "SPU_",
    "站点_",
    "运营_",
    "判断_销量下降大于站点平均下降销量_1",
    "判断_销额环比下降额*下降幅度",
    "判断_销额下降重点关注",
    "销量_当前周期",
    "销量_环比周期",
    "销量_同比周期的环比周期",
    "销量_环比数值变化",
    "销量_环比",
    "销量_同期环比",
    "销额_当前周期",
    "销额_环比周期",
    "销额_同比周期的环比周期",
    "销额_环比数值变化",
    "销额_环比",
    "销额_同期环比",
    "客单价_当前周期",
    "客单价_环比周期",
    "客单价_同比周期的环比周期",
    "客单价_环比",
    "客单价_同期环比",
    "小类排名_当前周期",
    "小类排名_环比周期",
    "小类排名_同比周期的环比周期",
    "小类排名_环比排名变化",
    "广告占比_当前周期",
    "广告占比_环比周期",
    "广告占比_同比周期的环比周期",
    "广告占比_环比数值变化",
    "广告占比_同期环比数值变化",
    "判断_销量下降大于站点平均下降销量_2",
    "判断_利润环比下降额*下降幅度",
    "判断_利润下降重点关注",
    "利润_当前周期",
    "利润_环比周期",
    "利润_同比周期的环比周期",
    "利润_环比数值变化",
    "利润_环比",
    "利润_同期环比",
]

_FOCUS_T_SELECTED = [
    "产品线_",
    "SPU_",
    "站点_",
    "运营_",
    "判断_销额同比下降额*下降幅度",
    "判断_销额下降重点关注",
    "销量_当前周期",
    "销量_环比周期",
    "销量_同比周期",
    "销量_同比数值变化",
    "销量_同比",
    "销额_当前周期",
    "销额_同比周期",
    "销额_同比数值变化",
    "销额_同比",
    "客单价_当前周期",
    "客单价_同比周期",
    "客单价_同比",
    "小类排名_当前周期",
    "小类排名_同比周期",
    "小类排名_同比排名变化",
    "广告占比_当前周期",
    "广告占比_同比周期",
    "广告占比_同比数值变化",
    "判断_利润同比下降额*下降幅度",
    "判断_利润下降重点关注",
    "利润_当前周期",
    "利润_同比周期",
    "利润_同比数值变化",
    "利润_同比",
]

_FOCUS_H = _FocusSpec(
    change="销额_环比数值变化",
    ratio="销额_环比",
    amount_judge="判断_销额环比下降额*下降幅度",
    amount_focus="判断_销额下降重点关注",
    profit_change="利润_环比数值变化",
    profit_ratio="利润_环比",
    profit_judge="判断_利润环比下降额*下降幅度",
    profit_focus="判断_利润下降重点关注",
    selected=_FOCUS_H_SELECTED,
    quantity_change="销量_环比数值变化",
    quantity_judge="判断_销量下降大于站点平均下降销量_1",
    quantity_judge_dup="判断_销量下降大于站点平均下降销量_2",
)

_FOCUS_T = _FocusSpec(
    change="销额_同比数值变化",
    ratio="销额_同比",
    amount_judge="判断_销额同比下降额*下降幅度",
    amount_focus="判断_销额下降重点关注",
    profit_change="利润_同比数值变化",
    profit_ratio="利润_同比",
    profit_judge="判断_利润同比下降额*下降幅度",
    profit_focus="判断_利润下降重点关注",
    selected=_FOCUS_T_SELECTED,
)


def _build_focus(new_df: pd.DataFrame, spec: _FocusSpec) -> pd.DataFrame:
    """生成「重点关注」表: 先挑出销额下降的行算判断列, 再把其余行拼回表尾。"""
    kf = new_df.copy()
    kf = kf[kf[spec.change] < 0]
    kf = kf.sort_values(["站点_", spec.change], ascending=[True, True]).reset_index(drop=True)

    kf[spec.amount_judge] = np.where(
        kf[spec.change] < 0,
        kf[spec.change] * (-kf[spec.ratio]),
        np.nan,
    )

    if spec.quantity_change is not None and spec.quantity_judge is not None:
        filtered = kf[kf[spec.quantity_change] < 0]
        mean_values = filtered.groupby("站点_")[spec.quantity_change].mean()
        station_mean = kf["站点_"].map(mean_values).fillna(0)
        kf[spec.quantity_judge] = np.where(
            (kf[spec.quantity_change] < 0) & (kf[spec.quantity_change] < station_mean),
            "是",
            "",
        )

    amount_signal = kf[spec.amount_judge] < kf.groupby("站点_")[spec.amount_judge].transform("mean")
    if spec.quantity_judge is not None:
        amount_signal &= kf[spec.quantity_judge] == "是"
    kf[spec.amount_focus] = np.where(amount_signal, "重点关注", "")

    kf[spec.profit_judge] = np.where(
        kf[spec.profit_change] < 0,
        kf[spec.profit_change] * (-kf[spec.profit_ratio]),
        np.nan,
    )

    profit_signal = kf[spec.profit_judge] < kf.groupby("站点_")[spec.profit_judge].transform("mean")
    if spec.quantity_judge is not None and spec.quantity_judge_dup is not None:
        kf[spec.quantity_judge_dup] = kf[spec.quantity_judge]
        profit_signal &= kf[spec.quantity_judge_dup] == "是"
    kf[spec.profit_focus] = np.where(profit_signal, "重点关注", "")

    kf[spec.amount_judge] = kf[spec.amount_judge].fillna("")
    kf[spec.profit_judge] = kf[spec.profit_judge].fillna("")

    selected = spec.selected
    kf = kf[selected]

    rest = new_df[new_df[spec.change] >= 0]
    for col in [c for c in rest.columns if c not in kf.columns]:
        rest[col] = ""
    final = pd.concat([kf, rest], ignore_index=True)[selected].fillna("")
    final = final.sort_values(["站点_", spec.change], ascending=[True, True]).reset_index(drop=True)
    return final


def _aux_columns() -> list[str]:
    """辅助表固定列顺序(与原脚本 ``new_columns`` 一致,共 52 列)。"""
    return [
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


def split_by_group(merged: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """按「组别」把清洗后明细拆成两份: 深圳 / 其他(组别非「深圳」的所有行,含空组别)。"""
    return {
        GROUP_SHENZHEN: merged[merged["组别"] == GROUP_SHENZHEN],
        GROUP_OTHER: merged[merged["组别"] != GROUP_SHENZHEN],
    }


def compare(rows: list[SalesRow]) -> dict[str, pd.DataFrame]:
    """对比层唯一入口: 只认 list[SalesRow],不关心数据来自 Excel 还是 API。

    内部一次性转回 DataFrame 后全部向量化计算,复杂度与原实现持平。
    返回 6 个 sheet: 深圳与其他各 3 个, sheet 名形如 ``深圳-重点关注_环比``。

    :raises ValueError: 没有数据行,或分类(日期)不是恰好 4 个唯一值时
    """
    if not rows:
        raise ValueError("没有可对比的数据行")
    merged = frame_from_rows(rows)

    result: dict[str, pd.DataFrame] = {}
    for group, data in split_by_group(merged).items():
        for sheet, frame in build_comparison(data).items():
            result[f"{group}-{sheet}"] = frame
    return result
