"""relation_table 清洗层: 合并后统一清洗

规则:
1. 站点: 去括号及内容(US(美)→US);含「未匹配」→ 空
2. 店铺: 保留来源原值,不重构;店铺/MSKU 只去首尾空白(含 NBSP 等不可见字符),
   否则「DT-GBX01-S-Black\\xa0」和「DT-GBX01-S-Black」会被当成两个 MSKU,
   「店铺&MSKU」组合键也会和明细列对不上
3. 占位符「-」: 数据列精确匹配后置空
4. MSKU 为空 → 删行(SKU 为空保留);MSKU 为 合计/总计/小计 的表尾汇总行 → 删行
5. 分组间重复: 暂不处理(跨分组本就不合并)
"""

from __future__ import annotations

import pandas as pd

from maxtech_backend.tools.relation_table.constants import (
    BRACKET_PATTERN,
    DATA_COLS,
    PLACEHOLDER,
    TOTAL_LABELS,
    UNMATCHED,
)


def clean(frame: pd.DataFrame) -> pd.DataFrame:
    """对单个渠道的合并结果执行统一清洗,返回清洗后的副本。

    入参 frame 为该渠道合并后的原始表(含「站点」「店铺」「MSKU」及 DATA_COLS 数据列)。
    全部操作都在副本上进行,不改动调用方持有的原表;
    清洗规则与模块 docstring 的 1~5 条一一对应。
    """
    # 复制一份再改
    out = frame.copy()

    # 1. 站点: 先去除首尾空白,再删掉括号及其中的内容(US(美) -> US),
    #    最后把含「未匹配」的脏值统一置为空串,便于后续按站点归并
    #    末尾再 strip 一次: 括号内容被删后可能残留空格(如 "US (美)" -> "US ")
    site = (
        out["站点"].astype(str).str.strip().str.replace(BRACKET_PATTERN, "", regex=True).str.strip()
    )

    # mask: 条件为真处替换为 "",即「含未匹配」-> 空;na=False 让缺失值不参与匹配
    out["站点"] = site.mask(site.str.contains(UNMATCHED, na=False), "")

    # 2. 店铺/MSKU 只去首尾空白(NBSP 等也算),不动内部空格;
    #    避免同一 MSKU 因不可见空白被拆成两条,导致「店铺&MSKU」组合键对不上明细列。
    #    注意 astype(str) 会把缺失值变成字面量 "nan",这里的处理按上游合并结果约定,
    #    如需保留真正的缺失值应在合并阶段就统一
    for col in ("店铺", "MSKU"):
        out[col] = out[col].astype(str).str.strip()

    # 3. 占位符「-」精确匹配置空(全部数据列):
    #    只匹配整格内容恰为 "-" 的情况,避免误伤 "A-B" 这类正常值
    for col in DATA_COLS:
        out[col] = out[col].mask(out[col].astype(str).str.strip() == PLACEHOLDER, "")

    # 4a. 表尾汇总行删除(MSKU = 合计/总计/小计):
    #     先把 MSKU 规整成去空白后的字符串再比对标签集合,~ 取反保留非汇总行
    msku = out["MSKU"].astype(str).str.strip()
    out = out[~msku.isin(TOTAL_LABELS)]

    # 4b. MSKU 为空删行(SKU 为空保留):
    #     MSKU 是关系表的行标识,为空即无效行;SKU 为空仍有意义,故不在此删除
    out = out[out["MSKU"].astype(str).str.strip() != ""]

    # 删行后索引出现空洞,重置为 0..n-1 连续索引,丢弃旧索引避免下游按索引对齐出错
    return out.reset_index(drop=True)
