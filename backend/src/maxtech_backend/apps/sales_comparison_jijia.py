"""应用: 销量对比-积加（4 周期「销售表现」+ 人工关系表 → 环比/同比/重点关注）。"""

from __future__ import annotations

from maxtech_backend.apps._sales_comparison import build_app
from maxtech_backend.tools.sales_comparison.adapters import JIJIA

APP = build_app(JIJIA)
