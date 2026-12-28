"""站点名 ↔ 站点代码的唯一映射。

领星导出的站点列是中文名(美国/英国…), 关系表与销量对比都按代码(US/UK…)对齐,
两边用的必须是同一张表, 否则同一份数据在上下游会被认成两个站点。
未识别的中文名由调用方置空并告警(补这里即可)。
"""

from __future__ import annotations

SITE_CODE: dict[str, str] = {
    "美国": "US",
    "加拿大": "CA",
    "英国": "UK",
    "德国": "DE",
    "西班牙": "ES",
    "法国": "FR",
    "意大利": "IT",
    "澳洲": "AU",
    "日本": "JP",
    "阿联酋": "AE",
    "荷兰": "NL",
    "爱尔兰": "IE",
    "沙特阿拉伯": "SA",
    "墨西哥": "MX",
    "巴西": "BR",
    "比利时": "BE",
    "波兰": "PL",
    "瑞典": "SE",
    "土耳其": "TR",
}

SITE_CODES: frozenset[str] = frozenset(SITE_CODE.values())
