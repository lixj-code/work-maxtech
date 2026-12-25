"""库存库龄的文件命名与 CLI 默认目录。

提取(``process_result.py``)、合并(``merge_results.py``)、网站编排(``pipeline.py``)
三处共用; 网站侧永远显式传目录, ``SRC_DIR`` 只对 CLI 生效。
"""

from __future__ import annotations

SRC_DIR = r"D:\Download"  # CLI 默认读取目录
PATTERN = "亚马逊物流库存-自定义导出-*.xlsx"  # 亚马逊后台的库存导出
OUT_SUFFIX = " - 处理结果.xlsx"  # 逐文件提取结果
MERGED_NAME = "亚马逊物流库存-处理结果-合并.xlsx"  # 合并后的成品
