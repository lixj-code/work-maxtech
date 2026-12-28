"""F7 三个应用插件的注册、预检、子进程执行与文档接口测试。"""

from __future__ import annotations

import fnmatch
import multiprocessing as mp
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from openpyxl.styles import PatternFill

from maxtech_backend import registry
from maxtech_backend.api import docs as docs_api
from maxtech_backend.main import app as fastapi_app
from maxtech_backend.tools.operation_table.constants import SOURCES as OP_SOURCES
from maxtech_backend.tools.operation_table.constants import output_name as op_output_name
from maxtech_backend.tools.outlet_recommendation.constants import (
    DICT_SHEET,
    FILTER_VALUE,
    OUTPUT_COLS,
)
from maxtech_backend.tools.outlet_split.constants import GROUP_HEADER, PATTERN, SHEET_NAME
from maxtech_backend.worker import worker_main

client = TestClient(fastapi_app)
HEADERS = {"X-Tool-Web": "1"}

APP_IDS = ("outlet_recommendation", "outlet_split", "operation_table")


def _prepare_outlet_input(root: Path) -> Path:
    folder = root / "奥特莱推荐输入"
    folder.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "文件名": ["AME-US-NA_x.txt", "AME-US-NA_y.txt"],
            "snapshot-date": ["2026-12-07", "2026-12-07"],
            "sku": ["SKU-1", "SKU-2"],
            "recommended-action": [FILTER_VALUE, "Edit listing"],
            "your-price": [23.99, 10.0],
        }
    ).to_excel(folder / "fba_inventory US 2026-12-08.xlsx", index=False)
    return folder


def _prepare_split_input(root: Path) -> Path:
    folder = root / "奥特莱推荐"
    folder.mkdir(parents=True, exist_ok=True)
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = SHEET_NAME
    headers = [f"列{i}" for i in range(1, 33)] + [GROUP_HEADER]
    for col, name in enumerate(headers, start=1):
        sheet.cell(row=1, column=col, value=name)
    for row_idx, group in enumerate(("US-昆明", "US-深圳"), start=2):
        for col in range(1, 33):
            sheet.cell(row=row_idx, column=col, value=f"v{row_idx}-{col}")
        sheet.cell(row=row_idx, column=33, value=group)
    sheet["A2"].fill = PatternFill(start_color="FFFFFF00", end_color="FFFFFF00", fill_type="solid")
    book.save(folder / "奥特莱推荐--2026.12.08.xlsx")
    return folder


def _prepare_operation_input(root: Path) -> Path:
    folder = root / "运营表"
    folder.mkdir(parents=True, exist_ok=True)
    for source in OP_SOURCES:
        columns = {col.src: ["A-1", "A-2"] for col in source.columns}
        frame = pd.DataFrame(columns)
        for sheet in [source.sheet] if source.sheet else ["Sheet1"]:
            file_path = folder / source.patterns[0].replace("*", "test")
            with pd.ExcelWriter(file_path, engine="xlsxwriter") as writer:
                frame.to_excel(writer, sheet_name=sheet, index=False, startrow=source.header)
    return folder


def _run_worker_subprocess(app_id: str, input_dir: Path, out_dir: Path) -> dict:
    ctx = mp.get_context("spawn")
    queue = ctx.Queue()
    cancel_event = ctx.Event()
    proc = ctx.Process(
        target=worker_main,
        args=(
            f"test-{app_id}",
            app_id,
            str(out_dir),
            {"input_dir": str(input_dir)},
            {},
            {},
            queue,
            cancel_event,
        ),
    )
    proc.start()
    finish = None
    while True:
        event = queue.get(timeout=120)
        if event.get("type") == "finish":
            finish = event
            break
    proc.join(timeout=10)
    assert finish is not None
    return finish


@pytest.mark.parametrize("app_id", APP_IDS)
def test_f7_app_registered_and_weights(app_id: str) -> None:
    app_spec = registry.get_app(app_id)
    assert app_spec.total_weight == 100
    assert sum(s.weight for s in app_spec.stages) == 100

    detail = client.get(f"/api/apps/{app_id}")
    assert detail.status_code == 200
    data = detail.json()
    assert data["id"] == app_id
    assert sum(s["weight"] for s in data["stages"]) == 100


def test_f7_preflight_ok(tmp_path: Path) -> None:
    cases = [
        ("outlet_recommendation", _prepare_outlet_input(tmp_path)),
        ("outlet_split", _prepare_split_input(tmp_path)),
        ("operation_table", _prepare_operation_input(tmp_path)),
    ]
    for app_id, input_dir in cases:
        response = client.post(
            "/api/runs/preflight",
            json={"app_id": app_id, "inputs": {"input_dir": str(input_dir)}},
            headers=HEADERS,
        )
        assert response.status_code == 200, response.text
        assert response.json()["ok"] is True, (app_id, response.json())


def test_f7_subprocess_and_outputs(tmp_path: Path) -> None:
    # 1. outlet_recommendation
    rec_in = _prepare_outlet_input(tmp_path)
    rec_out = tmp_path / "out_rec"
    finish = _run_worker_subprocess("outlet_recommendation", rec_in, rec_out)
    assert finish["status"] == "succeeded", finish.get("error")
    rec_files = list(rec_out.glob("奥特莱推荐-fba_inventory-统一字段.xlsx"))
    assert len(rec_files) == 1
    with pd.ExcelFile(rec_files[0]) as book:
        assert "全部站点" in book.sheet_names
        assert DICT_SHEET in book.sheet_names
        combined = pd.read_excel(book, sheet_name="全部站点")
        assert list(combined.columns) == OUTPUT_COLS
        assert len(combined) == 1
        assert combined.loc[0, "recommended-action"] == FILTER_VALUE

    # 2. outlet_split
    split_in = _prepare_split_input(tmp_path)
    split_out = tmp_path / "out_split"
    finish = _run_worker_subprocess("outlet_split", split_in, split_out)
    assert finish["status"] == "succeeded", finish.get("error")
    split_files = sorted(p for p in split_out.iterdir() if fnmatch.fnmatch(p.name, PATTERN))
    assert len(split_files) == 2
    for path in split_files:
        book = openpyxl.load_workbook(path, data_only=False)
        ws = book[SHEET_NAME]
        formulas = [
            cell.value
            for row in ws.iter_rows(min_row=2, max_col=32)
            for cell in row
            if isinstance(cell.value, str) and cell.value.startswith("=")
        ]
        assert formulas == []
        assert ws.max_column == 32
        if "昆明" in path.name:
            assert ws["A2"].fill.start_color.rgb in ("FFFFFF00", "00FFFF00")

    # 3. operation_table
    op_in = _prepare_operation_input(tmp_path)
    op_out = tmp_path / "out_op"
    finish = _run_worker_subprocess("operation_table", op_in, op_out)
    assert finish["status"] == "succeeded", finish.get("error")
    op_files = list(op_out.glob(op_output_name()))
    assert len(op_files) == 1
    with pd.ExcelFile(op_files[0]) as book:
        for source in OP_SOURCES:
            assert source.out_sheet in book.sheet_names


@pytest.mark.parametrize("app_id", APP_IDS)
def test_f7_docs_endpoint(app_id: str) -> None:
    response = client.get(f"/api/docs/{app_id}")
    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == app_id
    assert len(payload["markdown"]) > 100


def test_docs_unknown_app_404() -> None:
    response = client.get("/api/docs/no_such_app_f7")
    assert response.status_code == 404


def test_operation_table_partial_sources_preflight_and_run(tmp_path: Path) -> None:
    """只放部分源文件时 preflight ok=True(缺组降级 warning),
    run 只出对应 sheet; 全缺时 ok=False。"""
    app_spec = registry.get_app("operation_table")
    empty_dir = tmp_path / "空目录"
    empty_dir.mkdir()
    empty_pre = client.post(
        "/api/runs/preflight",
        json={"app_id": "operation_table", "inputs": {"input_dir": str(empty_dir)}},
        headers=HEADERS,
    ).json()
    assert empty_pre["ok"] is False

    # 只放导出产品(1 组) -> preflight ok=True 且 level 降为 warning, 只出「产品成本」
    partial_dir = tmp_path / "只放一组"
    partial_dir.mkdir()
    pd.DataFrame({"*SKU": ["S-1"], "采购成本(CNY)": [12.5]}).to_excel(
        partial_dir / "导出产品-按SKU-1.xlsx", sheet_name="产品", index=False
    )
    one_pre = client.post(
        "/api/runs/preflight",
        json={"app_id": "operation_table", "inputs": {"input_dir": str(partial_dir)}},
        headers=HEADERS,
    ).json()
    assert one_pre["ok"] is True
    levels = {check["level"] for check in one_pre["checks"]}
    assert "warning" in levels

    out_one = tmp_path / "out_partial_one"
    finish = _run_worker_subprocess("operation_table", partial_dir, out_one)
    assert finish["status"] == "succeeded", finish.get("error")
    with pd.ExcelFile(next(out_one.glob("运营表-*.xlsx"))) as book:
        assert book.sheet_names == ["产品成本"]

    # 放两组源文件(导出产品 + Listing) -> preflight ok=True, 出两张对应 sheet
    two_dir = tmp_path / "放两组"
    two_dir.mkdir()
    pd.DataFrame({"*SKU": ["S-1"], "采购成本(CNY)": [12.5]}).to_excel(
        two_dir / "导出产品-按SKU-1.xlsx", sheet_name="产品", index=False
    )
    listing_src = OP_SOURCES[2]
    listing_cols = {col.src: ["美国"] for col in listing_src.columns}
    pd.DataFrame(listing_cols).to_excel(two_dir / "Listing US.xlsx", index=False)
    two_pre = client.post(
        "/api/runs/preflight",
        json={"app_id": "operation_table", "inputs": {"input_dir": str(two_dir)}},
        headers=HEADERS,
    ).json()
    assert two_pre["ok"] is True

    out_two = tmp_path / "out_partial_two"
    finish = _run_worker_subprocess("operation_table", two_dir, out_two)
    assert finish["status"] == "succeeded", finish.get("error")
    with pd.ExcelFile(next(out_two.glob("运营表-*.xlsx"))) as book:
        assert book.sheet_names == ["产品成本", "Listing"]
    assert app_spec.preflight is not None


def test_docs_missing_markdown_404(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    empty_docs = tmp_path / "empty_docs"
    empty_docs.mkdir()
    monkeypatch.setattr(docs_api, "_DOC_DIRS", (empty_docs,))
    response = client.get("/api/docs/outlet_recommendation")
    assert response.status_code == 404


def test_docs_path_traversal_blocked() -> None:
    for url in ("/api/docs/..%2F..%2Fpyproject", "/api/docs/..%2Fapps"):
        response = client.get(url)
        assert response.status_code != 200
