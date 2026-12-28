"""F6 第二批应用（库存库龄 / 库存状况报告 / 库存表汇总 / C类产品）插件与端到端测试。"""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

from maxtech_backend import registry
from maxtech_backend.apps import (
    c_product,
    fba_inventory,
    fba_inventory_health_report,
    inventory_summary,
)
from maxtech_backend.execution import RunContext
from maxtech_backend.main import app

F6_APPS = (
    fba_inventory.APP,
    fba_inventory_health_report.APP,
    inventory_summary.APP,
    c_product.APP,
)


def _run(app_spec, tmp_path: Path, inputs: dict) -> Path:
    output_dir = tmp_path / "out"
    output_dir.mkdir(parents=True, exist_ok=True)
    ctx = RunContext(
        run_id="test-f6",
        app=app_spec,
        output_dir=output_dir,
        inputs=inputs,
        inputs_origin={},
        options={},
        emit=lambda _event: None,
    )
    app_spec.run(ctx)
    return output_dir


@pytest.mark.parametrize("app_spec", F6_APPS, ids=lambda a: a.id)
def test_f6_registry_and_contract(app_spec, client: TestClient) -> None:
    registry.reload()
    assert app_spec.total_weight == 100
    assert registry.get_app(app_spec.id).id == app_spec.id

    response = client.get(f"/api/apps/{app_spec.id}")
    assert response.status_code == 200
    spec = response.json()
    assert sum(s["weight"] for s in spec["stages"]) == 100

    doc = client.get(f"/api/docs/{app_spec.id}")
    assert doc.status_code == 200
    assert doc.json()["id"] == app_spec.id
    assert doc.json()["markdown"].strip()

    missing = client.get(f"/api/docs/{app_spec.id}-not-exist")
    assert missing.status_code == 404
    assert "error" in missing.json()


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


# ---------------------------------------------------------------- 库存库龄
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
    frame.to_excel(path, index=False)


def test_fba_inventory_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "库存库龄"
    input_dir.mkdir()
    _write_fba_export(
        input_dir / "亚马逊物流库存-自定义导出-2025.11.01.xlsx",
        [
            {"站点": "US", "SKU": "S1", "MSKU": "M1", "FNSKU": "F1", "0~30天": 5},
            {"站点": "US", "SKU": "S2", "MSKU": "M2", "FNSKU": "F2", "0~30天": 0},
        ],
    )
    _write_fba_export(
        input_dir / "亚马逊物流库存-自定义导出-2025.11.02.xlsx",
        [{"站点": "DE", "SKU": "S3", "MSKU": "M3", "FNSKU": "F3", "31~60天": 7}],
    )

    pf = fba_inventory.APP.preflight({"input_dir": str(input_dir)})
    assert pf["ok"] is True

    out = _run(fba_inventory.APP, tmp_path, {"input_dir": str(input_dir), "merge": True})
    merged = out / "亚马逊物流库存-处理结果-合并.xlsx"
    assert merged.is_file()
    df = pd.read_excel(merged)
    assert df.shape[0] == 2  # 合计=0 的行被过滤
    assert list(df.columns)[-1] == "合计"
    assert sorted(df["MSKU"].tolist()) == ["M1", "M3"]
    assert len(list(out.glob("* - 处理结果.xlsx"))) == 2

    out_no_merge = tmp_path / "out_nomerge"
    out_no_merge.mkdir(parents=True, exist_ok=True)
    kinds: list[str] = []

    def emit(ev: dict) -> None:
        if ev.get("type") == "artifact":
            kinds.append(ev.get("artifact", {}).get("kind") or ev.get("kind"))

    ctx = RunContext(
        run_id="test-f6-nm",
        app=fba_inventory.APP,
        output_dir=out_no_merge,
        inputs={"input_dir": str(input_dir), "merge": False},
        inputs_origin={},
        options={},
        emit=emit,
    )
    fba_inventory.APP.run(ctx)
    assert not (out_no_merge / "亚马逊物流库存-处理结果-合并.xlsx").exists()
    files = list(out_no_merge.glob("* - 处理结果.xlsx"))
    assert len(files) == 2
    assert kinds == ["result", "result"], f"merge=False 应全部按 result 上报, 实际 {kinds}"


# ---------------------------------------------------------------- 库存状况报告
def test_fba_inventory_health_report_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "库存状况报告"
    input_dir.mkdir()
    (
        input_dir / "AME-US-NA_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_a.txt"
    ).write_text("sku\tasin\nM1\tB001\n", encoding="utf-8")
    (
        input_dir / "AVO-US-NA_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_b.txt"
    ).write_text("sku\tasin\nM2\tB002\n", encoding="utf-8")
    pf = fba_inventory_health_report.APP.preflight({"input_dir": str(input_dir)})
    assert pf["ok"] is True

    out = _run(fba_inventory_health_report.APP, tmp_path, {"input_dir": str(input_dir)})
    merged = out / "fba_inventory US 2026-11-26.xlsx"
    assert merged.is_file()
    df = pd.read_excel(merged)
    assert list(df.columns) == ["文件名", "sku", "asin"]
    assert sorted(df["sku"].tolist()) == ["M1", "M2"]


# ---------------------------------------------------------------- 库存表汇总
def _write_summary_book(path: Path, msku: str) -> None:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "库存监测"
    ws.append(
        [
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
    )
    ws.append(["3C", "B001", "P1", "S1", msku, 10, 100, 3.5, 3.2, 4, "张三"])
    ws.cell(2, 5).fill = PatternFill("solid", start_color="FFFFFF00", end_color="FFFFFF00")
    ws.cell(2, 5).comment = Comment("3个月内新品", "运营")
    wb.save(path)


def test_inventory_summary_keeps_color_and_comment(tmp_path: Path) -> None:
    input_dir = tmp_path / "库存表汇总"
    input_dir.mkdir()
    _write_summary_book(input_dir / "US1库存-12.7.xlsx", "MSKU-NEW")
    pf = inventory_summary.APP.preflight({"input_dir": str(input_dir)})
    assert pf["ok"] is True

    out = _run(
        inventory_summary.APP,
        tmp_path,
        {"input_dir": str(input_dir), "exclude_ops": "（不排除任何运营）"},
    )
    files = list(out.glob("库存表汇总-*.xlsx"))
    assert len(files) == 1
    wb = openpyxl.load_workbook(files[0])
    assert wb.sheetnames[0] == "合并"
    for name in ("合并", "US"):
        ws = wb[name]
        msku_col = 6 if name == "合并" else 5
        cell = ws.cell(2, msku_col)
        assert cell.fill.fgColor.rgb == "FFFFFF00"
        assert cell.comment is not None and "新品" in cell.comment.text


def test_inventory_summary_empty_and_token_via_resolve_inputs(tmp_path: Path) -> None:
    from maxtech_backend.inputs import resolve_inputs
    from maxtech_backend.tools.inventory_summary.constants import EXCLUDE_OPERATORS

    input_dir = tmp_path / "库存表汇总"
    input_dir.mkdir()
    # 两行：一行运营在默认黑名单里（取 EXCLUDE_OPERATORS 首项），一行普通运营
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "库存监测"
    ws.append(
        [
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
    )
    ws.append(["3C", "B0", "P0", "S0", "M-BLACK", 1, 1, 1, 1, 1, EXCLUDE_OPERATORS[0]])
    ws.append(["3C", "B1", "P1", "S1", "M-KEEP", 1, 1, 1, 1, 1, "张三"])
    wb.save(input_dir / "US1库存-12.7.xlsx")

    # 1) 网页传空串：resolve_inputs 回填默认黑名单（契约行为），产物少 1 行
    resolved_empty, _, _ = resolve_inputs(
        inventory_summary.APP, {"input_dir": str(input_dir), "exclude_ops": ""}
    )
    assert resolved_empty["exclude_ops"] == ",".join(EXCLUDE_OPERATORS)
    out1 = _run(inventory_summary.APP, tmp_path, resolved_empty)
    assert list(out1.glob("库存表汇总-*.xlsx"))
    df1 = pd.read_excel(list(out1.glob("库存表汇总-*.xlsx"))[0], sheet_name="US")
    assert df1["MSKU"].tolist() == ["M-KEEP"]

    # 2) 传哨兵值：不排除任何人，黑名单运营也保留
    resolved_token, _, _ = resolve_inputs(
        inventory_summary.APP,
        {"input_dir": str(input_dir), "exclude_ops": "（不排除任何运营）"},
    )
    out2 = tmp_path / "out_token"
    out2.mkdir()
    ctx = RunContext(
        run_id="t2",
        app=inventory_summary.APP,
        output_dir=out2,
        inputs=resolved_token,
        inputs_origin={},
        options={},
        emit=lambda _e: None,
    )
    inventory_summary.APP.run(ctx)
    df2 = pd.read_excel(list(out2.glob("库存表汇总-*.xlsx"))[0], sheet_name="US")
    assert sorted(df2["MSKU"].tolist()) == ["M-BLACK", "M-KEEP"]


# ---------------------------------------------------------------- C 类产品
def test_c_product_end_to_end(tmp_path: Path) -> None:
    input_dir = tmp_path / "C类产品"
    input_dir.mkdir()
    pd.DataFrame(
        [["3C", "S1", "US-1", "张三", "CZ"], ["3C", "S2", "US-2", "张三", "N"]],
        columns=["品类", "SKU", "MSKU", "运营", "分类"],
    ).to_excel(input_dir / "US1库存-12.15.xlsx", sheet_name="库存监测", index=False)

    pf = c_product.APP.preflight({"input_dir": str(input_dir)})
    assert pf["ok"] is True

    out = _run(c_product.APP, tmp_path, {"input_dir": str(input_dir)})
    files = list(out.glob("C类产品-*.xlsx"))
    assert len(files) == 1
    df = pd.read_excel(files[0])
    assert list(df.columns) == ["站点", "分类", "MSKU"]
    assert df.to_dict("records") == [{"站点": "US", "分类": "CZ", "MSKU": "US-1"}]


# ---------------------------------------------------------------- 子进程跑通
@pytest.mark.parametrize(
    "app_id, folder_name, writer, extra_inputs",
    [
        (
            "fba_inventory",
            "库存库龄",
            lambda p: _write_fba_export(
                p / "亚马逊物流库存-自定义导出-2025.11.01.xlsx",
                [{"站点": "US", "SKU": "S1", "MSKU": "M1", "FNSKU": "F1", "0~30天": 5}],
            ),
            {"merge": True},
        ),
        (
            "fba_inventory_health_report",
            "库存状况报告",
            lambda p: (
                p / "AME-US-NA_库存状况报告_x_2026-11-01 00_00_00_2026-11-26 23_59_59_a.txt"
            ).write_text("sku\tasin\nM1\tB001\n", encoding="utf-8"),
            {},
        ),
        (
            "inventory_summary",
            "库存表汇总",
            lambda p: _write_summary_book(p / "US1库存-12.7.xlsx", "MSKU-1"),
            {"exclude_ops": "（不排除任何运营）"},
        ),
        (
            "c_product",
            "C类产品",
            lambda p: pd.DataFrame(
                [["3C", "S1", "US-1", "张三", "CZ"]],
                columns=["品类", "SKU", "MSKU", "运营", "分类"],
            ).to_excel(p / "US1库存-12.15.xlsx", sheet_name="库存监测", index=False),
            {},
        ),
    ],
    ids=["fba_inventory", "fba_inventory_health_report", "inventory_summary", "c_product"],
)
def test_f6_subprocess_worker_end_to_end(
    tmp_path: Path, app_id: str, folder_name: str, writer, extra_inputs: dict
) -> None:
    import multiprocessing as mp

    from maxtech_backend.worker import worker_main

    input_dir = tmp_path / folder_name
    input_dir.mkdir()
    writer(input_dir)
    out_dir = tmp_path / "outputs" / app_id

    ctx_mp = mp.get_context("spawn")
    queue = ctx_mp.Queue()
    cancel_event = ctx_mp.Event()
    proc = ctx_mp.Process(
        target=worker_main,
        args=(
            f"test-{app_id}",
            app_id,
            str(out_dir),
            {"input_dir": str(input_dir), **extra_inputs},
            {},
            {},
            queue,
            cancel_event,
        ),
    )
    proc.start()
    proc.join(timeout=90)
    assert not proc.is_alive(), f"{app_id} worker 子进程超时"

    events = []
    while not queue.empty():
        events.append(queue.get())
    finish = next((e for e in events if e.get("type") == "finish"), None)
    assert finish is not None, f"{app_id} 未收到 finish 事件: {events[-5:]}"
    assert finish["status"] == "succeeded", finish
    assert out_dir.is_dir() and any(out_dir.iterdir()), f"{app_id} 产物目录为空"
