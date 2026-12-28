# ruff: noqa: E501
"""F9 对拍用例构造器: 在指定目录下造一份「老站与新站完全共用」的输入数据与槽位参数。

口径来源: 老项目 ``tests/test_*.py`` 与新仓 ``backend/tests/test_*.py`` 已有的端到端 fixture 写法,
只造小而全的合成批次, 不依赖 ``D:\\待整理\\7`` 真实大目录。
所有文件名/目录名/日期都固定, 避免输入顺序或当天日期带来非业务差异。
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import openpyxl
import pandas as pd
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_3IN1 = REPO_ROOT / "backend" / "tests" / "fixtures" / "三合一-测试.xlsx"
OLD_FIXTURE_3IN1 = Path(r"D:\lixingjun\maxtexh自动化\tests\fixtures\三合一-测试.xlsx")


def _write_df(path: Path, frame: pd.DataFrame, sheet: str, startrow: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
        frame.to_excel(writer, sheet_name=sheet, index=False, startrow=startrow)


# ------------------------------------------------------------------ F5
def build_relation_table(root: Path) -> dict[str, Any]:
    """关系表: 5 类来源(含多值 MSKU 拆行、同名文件内去重、中文站点映射、库存状况店铺解析)。"""
    d = root / "关系表"
    d.mkdir(parents=True, exist_ok=True)
    _write_df(
        d / "Listing20261123-1.xlsx",
        pd.DataFrame(
            [
                {
                    "店铺": "ProCase-US",
                    "国家": "美国",
                    "ASIN": "B0C001",
                    "MSKU": "PC-IP15-BK",
                    "SKU": "PC-IP15-BK",
                    "SPU": "SPU-IP15",
                    "分类": "手机壳",
                    "亚马逊品牌": "ProCase",
                },
                {
                    "店铺": "ProCase-US",
                    "国家": "美国",
                    "ASIN": "B0C002",
                    "MSKU": "PC-IP15-CL",
                    "SKU": "PC-IP15-CL",
                    "SPU": "SPU-IP15",
                    "分类": "手机壳",
                    "亚马逊品牌": "ProCase",
                },
                {
                    "店铺": "ProCase-DE",
                    "国家": "德国",
                    "ASIN": "B0C003",
                    "MSKU": "DE-M1",
                    "SKU": "DE-S1",
                    "SPU": "SPU-DE",
                    "分类": "保护膜",
                    "亚马逊品牌": "ProCaseEU",
                },
            ]
        ),
        "Listing",
    )
    # 库存状况报告产物(领星组来源): 从「文件名」解析店铺与站点
    _write_df(
        d / "fba_inventory US 2026-11-26.xlsx",
        pd.DataFrame(
            [
                {"文件名": "AME-US-NA_库存状况报告_a.txt", "sku": "AME-M1", "asin": "B0AME1"},
                {"文件名": "AVO-US-NA_库存状况报告_b.txt", "sku": "AVO-M1", "asin": "B0AVO1"},
            ]
        ),
        "Sheet1",
    )
    # 产品表现(多值 MSKU 用逗号分隔 → 拆行)
    _write_df(
        d / "产品表现MSKU20261123-1.xlsx",
        pd.DataFrame(
            [
                {
                    "店铺": "ProCase-US",
                    "国家": "美国",
                    "ASIN": "B0C004",
                    "MSKU": "P-M1,P-M2",
                    "SKU": "P-S1,P-S2",
                    "SPU": "SPU-P",
                    "一级分类": "数据线",
                    "品牌": "ProCase",
                }
            ]
        ),
        "sheet1",
    )
    # 销量统计(分表显示)
    _write_df(
        d / "销量统计-MSKU-分表显示-11月.xlsx",
        pd.DataFrame(
            [
                {
                    "店铺": "ProCase-JP",
                    "国家": "日本",
                    "ASIN": "B0JP001",
                    "MSKU": "JP-M1",
                    "SKU": "JP-S1",
                    "一级分类": "耳机",
                    "品牌": "Sound",
                }
            ]
        ),
        "sheet1",
    )
    return {"input_dir": str(d)}


def build_three_in_one(root: Path) -> dict[str, Any]:
    """三合一: 优先用老仓 fixture(与新仓 fixture 一致), 额外放一个多周期文件验证目录扫描。"""
    d = root / "三合一合并"
    d.mkdir(parents=True, exist_ok=True)
    src_fixture = OLD_FIXTURE_3IN1 if OLD_FIXTURE_3IN1.is_file() else FIXTURE_3IN1
    shutil.copy2(src_fixture, d / "三合一-测试.xlsx")

    # 第二个文件覆盖「周期名不同 + 多站点 + 空值」组合，显式通过 source_file 指定它(显式文件口径)
    base = {
        "SPU": "SPU-2",
        "SKU": "SKU-2",
        "店铺": "T-UK",
        "国家": "英国",
        "小类": "线材",
        "备注": "x",
    }
    wb = {
        "利润": pd.DataFrame(
            [
                {**base, "站点": "UK", "W1": -3.5, "W2": 8},
                {**base, "站点": "UK", "W1": 1.5, "W2": None},
            ]
        ),
        "销量": pd.DataFrame([{**base, "站点": "UK", "W1": 4, "W2": 6}]),
        "销额": pd.DataFrame([{**base, "站点": "UK", "W1": 40, "W2": 60}]),
    }
    path = d / "三合一-第二批.xlsx"
    with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
        for name, frame in wb.items():
            frame.to_excel(writer, sheet_name=name, index=False)
    # 目录里有 2 份「三合一-*.xlsx」时, 显式 source_file 指定 fixture 文件(覆盖多文件消歧分支)
    return {"input_dir": str(d), "source_file": str(d / "三合一-测试.xlsx")}


def _sales_input(root: Path, source: str) -> dict[str, Any]:
    d = root / "销量对比"
    d.mkdir(parents=True, exist_ok=True)
    # 关系表前 15 列(A~O): 前 7 列按约定排布 + 3 个普通占位列 + 10月运营/组别(第 J/K 位惯例, 此处放 10/11 位)
    # + 4 个普通列凑满 15; 第 15 列之后(O 列之后)放「9月运营/9月组别」和「昆明」列, 验证「只保留前 15 列」口径。
    # 注意: 前 15 列里不能再放带「运营/组别」字样的别名, 否则 _normalize_relation_columns 会重命名出重复列。
    header15 = [
        "国家",
        "MSKU",
        "SKU",
        "SPU",
        "产品类目",
        "运营",
        "组别",
        "备注1",
        "备注2",
        "备注3",
        "其他A",
        "其他B",
        "其他C",
        "其他D",
        "备注4",
    ]
    tail = ["9月运营", "9月组别", "9月昆明组别"]
    rows = [
        ["US", "M1", "S1", "SPU1", "品类1", "运营A", "深圳"] + [""] * 8 + ["旧A", "旧G", "昆明"],
        ["US", "M2", "S2", "SPU2", "品类2", "运营B", "其他"] + [""] * 8 + ["旧A", "旧G", "昆明"],
        ["US", "M3", "S3", "SPU3", "品类3", "运营C", "深圳"] + [""] * 8 + ["旧A", "旧G", "昆明"],
    ]
    relation = pd.DataFrame(rows, columns=header15 + tail)
    _write_df(d / "关系表-测试.xlsx", relation, "关系表")

    periods = ["2026-10-01", "2026-09-24", "2025-10-01", "2025-09-24"]
    for period in periods:
        day = period.replace("-", ".")
        if source == "jijia":
            rows = []
            for msku, mult in (("M1", 1), ("M2", 2), ("M-UNMATCH", 1)):
                rows.append(
                    {
                        "日期": period,
                        "国家": "US",
                        "MSKU": msku,
                        "SKU": "",
                        "SPU": "",
                        "品类": "",
                        "销售负责人": "",
                        "销量": 10 * mult,
                        "销售额": 100.5 * mult,
                        "广告花费": -12.25 * mult,
                        "销售净毛利": 23.4 * mult,
                        "小类排名": 5 * mult,
                    }
                )
            name, sheet = f"销售表现MSKU-{day}~10.07.xlsx", "按月导出"
        else:
            rows = []
            for msku, mult in (("M1", 1), ("M2", 2), ("M-UNMATCH", 1)):
                rows.append(
                    {
                        "日期": period[:7],
                        "国家": "美国",
                        "MSKU": msku,
                        "SKU": "",
                        "SPU": "",
                        "销量": 10 * mult,
                        "销售额": 100.5 * mult,
                        "广告花费": 12.25 * mult,
                        "订单毛利润": 23.4 * mult,
                        "小类排名": f"手机壳: {5 * mult}" if period.startswith("2026") else "",
                        "负责人": "",
                        "一级分类": "",
                    }
                )
            # 领星周期从文件名区间取(跨月格式也测一组)
            start = f"{period[:4]}.{period[5:7]}.{period[8:]}"
            end = (
                f"{period[:4]}.{period[5:7]}.30"
                if period.endswith("01")
                else f"{period[:4]}.{period[5:7]}.30"
            )
            name, sheet = f"产品表现 MSKU 月 {start}-{end} 全站.xlsx", "sheet1"
        _write_df(d / name, pd.DataFrame(rows), sheet)
    return {"input_dir": str(d), "source": source}


# ------------------------------------------------------------------ F6
def _write_fba_export(path: Path, rows: list[dict]) -> None:
    base_cols = ["系统更新时间", "报告生成日期", "仓库", "站点", "SKU", "MSKU", "FNSKU"]
    age_cols = [
        "0~30天",
        "0~90天",
        "31~60天",
        "61~90天",
        "91~180天",
        "181~270天",
        "271~330天",
        "331~365天",
        "365天以上",
        "366~455天",
        "456天以上",
    ]
    frame = pd.DataFrame(rows)
    for col in base_cols + age_cols + ["冗余列"]:
        if col not in frame:
            frame[col] = 0
    frame = frame[base_cols + age_cols + ["冗余列"]]
    _write_df(path, frame, "Sheet1")


def build_fba_inventory(root: Path) -> dict[str, Any]:
    d = root / "库存库龄"
    d.mkdir(parents=True, exist_ok=True)
    _write_fba_export(
        d / "亚马逊物流库存-自定义导出-2025.11.01.xlsx",
        [
            {"站点": "US", "SKU": "S1", "MSKU": "M1", "FNSKU": "F1", "0~30天": 5, "91~180天": 2},
            {"站点": "US", "SKU": "S2", "MSKU": "M2", "FNSKU": "F2", "0~30天": 0},
        ],
    )
    _write_fba_export(
        d / "亚马逊物流库存-自定义导出-2025.11.02.xlsx",
        [{"站点": "DE", "SKU": "S3", "MSKU": "M3", "FNSKU": "F3", "31~60天": 7}],
    )
    return {"input_dir": str(d), "merge": True}


def build_fba_inventory_health_report(root: Path) -> dict[str, Any]:
    d = root / "库存状况报告"
    d.mkdir(parents=True, exist_ok=True)
    files = [
        (
            "AME-US-NA_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_a.txt",
            "sku\tasin\nM1\tB001\nM2\tB002\n",
        ),
        (
            "AVO-US-NA_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_b.txt",
            "sku\tasin\nM3\tB003\n",
        ),
        (
            "PUR--AE-AE_库存状况报告_x_2026-11-01 00_00_00_2026-11-27 23_59_59_c.txt",
            "sku\tasin\nAE1\tBAE1\n",
        ),
        (
            "LOL-JP-FE_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_d.txt",
            "sku\tasin\nJP1\tBJP1\n",
        ),
    ]
    for name, text in files:
        (d / name).write_text(text, encoding="utf-8")
    return {"input_dir": str(d)}


def _write_summary_book(path: Path, rows: list[list], *, jp_alias: bool = False) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "库存监测"
    header = [
        "品类",
        "(Child)ASIN",
        "产品编码",
        "SKU",
        "MSKU",
        "fulfillable",
        "30d销量",
        "7d日均销量",
        "加权日均销量",
        "1d日销量",
        "运营",
    ]
    if jp_alias:
        header[2] = "产品编号"
        header[5] = "T_fulfillable"
        header[9] = "1d销量"
    ws.append(header)
    wb.create_sheet("库存")
    for offset, row in enumerate(rows, start=2):
        ws.append(row)
        ws.cell(offset, 6).fill = PatternFill("solid", start_color="FFDAF7FA", end_color="FFDAF7FA")
        ws.cell(offset, 7).number_format = "0_);[Red]\\(0\\)"
        if row[4] and str(row[4]).startswith("M-NEW"):
            ws.cell(offset, 5).fill = PatternFill(
                "solid", start_color="FFFFFF00", end_color="FFFFFF00"
            )
            ws.cell(offset, 5).comment = Comment("3个月内新品", "运营")
    wb.save(path)


def build_inventory_summary(root: Path) -> dict[str, Any]:
    d = root / "库存表汇总"
    d.mkdir(parents=True, exist_ok=True)
    _write_summary_book(
        d / "US1库存-12.7.xlsx",
        [
            ["3C", "B001", "P1", "S1", "M-NEW-1", 10, 100, 3.5, 3.2, 4, "张三"],
            ["3C", "B002", "P2", "S2", "M-BLK-1", 5, 50, 1.0, 1.2, 1, "陈慧玲"],
        ],
    )
    _write_summary_book(
        d / "JP库存-12.7.xlsx",
        [["3C", "BJP1", "PJ1", "SJ1", "M-JP-1", 8, 20, 1.1, 1.3, 2, "李四"]],
        jp_alias=True,
    )
    # 「（不排除任何运营）」哨兵在老侧 pipeline 中不匹配任何运营(黑名单运营也保留),
    # 两侧传同一原始参数直接比较输入透传结果。
    return {"input_dir": str(d), "exclude_ops": "（不排除任何运营）"}


def build_c_product(root: Path) -> dict[str, Any]:
    d = root / "C类产品"
    d.mkdir(parents=True, exist_ok=True)
    head = ["品类", "SKU", "MSKU", "运营", "分类"]
    _write_df(
        d / "UK库存-12.14.xlsx",
        pd.DataFrame(
            [["3C", "S-1", "UK-1", "王五", "CZ"], ["3C", "S-2", "UK-2", "王五", "BY"]], columns=head
        ),
        "库存监测",
    )
    _write_df(
        d / "US1库存-12.15（汇总）.xlsx",
        pd.DataFrame(
            [
                ["3C", "S-3", "US-1", "张三", "CY"],
                ["3C", "S-4", "US-2", "张三", "CX"],
                ["3C", "S-5", "US-3", "张三", "N"],
                ["3C", "S-6", "  ", "张三", "CZ"],
                ["3C", "S-7", "US-7", "张三", None],
            ],
            columns=head,
        ),
        "库存监测",
    )
    return {"input_dir": str(d)}


# ------------------------------------------------------------------ F7
def build_outlet_recommendation(root: Path) -> dict[str, Any]:
    FILTER_VALUE = "Create Outlet deal"

    d = root / "奥特莱推荐-输入"
    d.mkdir(parents=True, exist_ok=True)
    common = {
        "文件名": ["AME-US-NA_a.txt", "AME-US-NA_b.txt", "AME-US-NA_c.txt"],
        "snapshot-date": ["2026-12-07"] * 3,
        "sku": ["SKU-1", "SKU-2", "SKU-3"],
        "recommended-action": [FILTER_VALUE, "Create Outlet deal ", "Edit listing"],
        "estimated-storage-cost-next-month": [4.63, 3.42, 1.0],
        "your-price": [23.99, 9.99, 1.0],
        "sales-price": [0, 0, 0],
        "recommended-sales-price": [11.99, 6.64, 0],
        "inv-age-271-to-365-days": [0, 19, 0],
        "inv-age-366-to-455-days": [0, 3, 0],
        "inv-age-456-plus-days": [0, 1, 0],
        "Short term historical days of supply": [0, 495, 0],
        "Long term historical days of supply": [687, 223.5, 0],
    }
    _write_df(d / "fba_inventory US 2026-12-08.xlsx", pd.DataFrame(common), "Sheet1")
    _write_df(
        d / "fba_inventory AU 2026-12-08.xlsx",
        pd.DataFrame(
            {
                "文件名": ["LOL-AU-AU_x.txt", "LOL-AU-AU_y.txt"],
                "snapshot-date": ["2026-12-07", "2026-12-07"],
                "sku": ["SKU-3", "SKU-4"],
                "recommended-action": [FILTER_VALUE, "CreateShippingPlan"],
                "inv-age-356-plus-days": [7, 2],
            }
        ),
        "Sheet1",
    )
    return {"input_dir": str(d)}


def build_outlet_split(root: Path) -> dict[str, Any]:
    GROUP_HEADER, SHEET_NAME = "分组", "Sheet1"

    d = root / "奥特莱推荐"
    d.mkdir(parents=True, exist_ok=True)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = SHEET_NAME
    header = ["配送费", "判断", "备注", "数量", "金额", GROUP_HEADER]
    for col, name in enumerate(header, start=1):
        ws.cell(row=1, column=col, value=name)
    rows = [
        [1.5, "做奥莱-奥莱盈利", "a", 2, 3.25, "US-昆明"],
        [2.5, "不做奥莱", "b", 4, 7.5, "US-昆明"],
        [3.5, "做奥莱-仓储费高", "c", 6, 9.75, "US-深圳"],
        [4.5, "降价", "d", 8, 12.5, None],
    ]
    for r, values in enumerate(rows, start=2):
        for c, value in enumerate(values, start=1):
            ws.cell(row=r, column=c, value=value)
    ws["B2"].fill = PatternFill(start_color="FFFFFF00", end_color="FFFFFF00", fill_type="solid")
    ws["B2"].font = Font(bold=True)
    ws["E2"].number_format = "0.00%"
    ws.column_dimensions["A"].width = 12.5
    ws.freeze_panes = "E2"
    wb.create_sheet("关系表")["A1"] = "不该出现在产物里"
    wb.save(d / "奥特莱推荐--2026.12.08.xlsx")
    return {"input_dir": str(d)}


def build_operation_table(root: Path) -> dict[str, Any]:
    d = root / "运营表"
    d.mkdir(parents=True, exist_ok=True)
    _write_df(
        d / "导出产品-按SKU-1.xlsx",
        pd.DataFrame(
            {
                "*SKU": ["A-1", "A-2", "A-2", " ", "B-1"],
                "采购成本(CNY)": [10.0, 20.0, 20.0, 5.0, 30.0],
            }
        ),
        "产品",
    )
    # 放两份「导出产品」测「只取最新一个文件」
    _write_df(
        d / "导出产品-按SKU-2.xlsx",
        pd.DataFrame({"*SKU": ["N-1", "N-2"], "采购成本(CNY)": [99.5, 88.25]}),
        "产品",
    )
    _write_df(
        d / "2026年12月份仓库物料库存明细-12.7.xlsx",
        pd.DataFrame(
            {"SKU": ["A-1", "A-2", "A-2", "C-1"], "产品重量(KG)": [0.5, 0.25, 0.25, 1.25]}
        ),
        "库存报表",
        startrow=3,
    )
    cols = ["国家", "MSKU", "ASIN", "父ASIN", "店铺", "运费", "价格", "优惠价", "评分"]
    _write_df(
        d / "Listing US.xlsx",
        pd.DataFrame(
            [
                ["美国", "M-1", "B01", "P1", "T-US", 0, 9.99, 8.99, 4.5],
                ["美国", "M-2", "B02", "", "T-US", 0, 12.99, 12.99, 4.0],
                ["美国", "M-2", "B02", "", "T-US", 0, 12.99, 12.99, 4.0],
            ],
            columns=cols,
        ),
        "sheet1",
    )
    _write_df(
        d / "Listing JP.xlsx",
        pd.DataFrame([["日本", "M-3", "B03", "", "T-JP", 500, 1500, 1400, 4.2]], columns=cols),
        "sheet1",
    )
    return {"input_dir": str(d)}


# key = (case_id, app_id, 参数摘要)
CASES: list[dict[str, Any]] = [
    {
        "case_id": "relation_table",
        "app_id": "relation_table",
        "build": build_relation_table,
        "label": "关系表(多来源合成)",
    },
    {
        "case_id": "three_in_one",
        "app_id": "three_in_one",
        "build": build_three_in_one,
        "label": "三合一(老 fixture + 多文件)",
    },
    {
        "case_id": "sales_comparison_jijia",
        "app_id": "sales_comparison",
        "label": "销量对比(积加 source=jijia)",
        "build": lambda root: _sales_input(root, "jijia"),
    },
    {
        "case_id": "sales_comparison_lingxing",
        "app_id": "sales_comparison",
        "old_app_id": "sales_comparison_lingxing",
        "label": "销量对比(领星 source=lingxing，对应老站 sales_comparison_lingxing 应用)",
        "build": lambda root: _sales_input(root, "lingxing"),
    },
    {
        "case_id": "fba_inventory",
        "app_id": "fba_inventory",
        "build": build_fba_inventory,
        "label": "库存库龄(merge=True)",
    },
    {
        "case_id": "fba_inventory_nomerge",
        "app_id": "fba_inventory",
        "label": "库存库龄(merge=False)",
        "build": build_fba_inventory,
        "inputs_override": {"merge": False},
    },
    {
        "case_id": "fba_inventory_health_report",
        "app_id": "fba_inventory_health_report",
        "build": build_fba_inventory_health_report,
        "label": "库存状况报告(多店铺/特殊前缀)",
    },
    {
        "case_id": "inventory_summary",
        "app_id": "inventory_summary",
        "build": build_inventory_summary,
        "label": "库存表汇总(哨兵名单/颜色批注)",
    },
    {
        "case_id": "c_product",
        "app_id": "c_product",
        "build": build_c_product,
        "label": "C类产品(筛 C 类与站点排序)",
    },
    {
        "case_id": "outlet_recommendation",
        "app_id": "outlet_recommendation",
        "build": build_outlet_recommendation,
        "label": "奥特莱推荐(20 列归一+筛 Outlet)",
    },
    {
        "case_id": "outlet_split",
        "app_id": "outlet_split",
        "build": build_outlet_split,
        "label": "奥特莱拆表(分组拆分/颜色/无公式)",
    },
    {
        "case_id": "operation_table",
        "app_id": "operation_table",
        "build": build_operation_table,
        "label": "运营表(三源取列)",
    },
]
