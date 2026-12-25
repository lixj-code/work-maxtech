"""库存状况报告: 文件名解析与「站点-日期」合并逻辑单测。

锁定规则本身: 站点取文件名第二段、日期取结束时间戳、同组合并加「文件名」列。
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from conftest import stub_app
from maxtech_backend.execution import RunContext
from maxtech_backend.tools.fba_inventory_health_report.pipeline import parse_filename, run

APP = stub_app("fba_inventory_health_report", ("group", "merge"))


# ------------------------------------------------------------------ 文件名解析
def test_parse_filename_site_and_date() -> None:
    name = (
        "AME-US-NA_库存状况报告_FBA Inventory Health Report_"
        "2026-10-28 00_00_00_2026-11-26 23_59_59_1795750735_28937.txt"
    )
    assert parse_filename(name) == ("US", "2026-11-26")


def test_parse_filename_various_sites() -> None:
    assert parse_filename("AVO-ES-EU_库存状况报告_x_2026-11-26 23_59_59_x.txt")[0] == "ES"
    assert parse_filename("LOL-JP-JP_库存状况报告_x_2026-11-26 23_59_59_x.txt")[0] == "JP"
    assert parse_filename("T-AU-AU_库存状况报告_x_2026-11-26 23_59_59_x.txt")[0] == "AU"


def test_parse_filename_shop_name_with_hyphen() -> None:
    """店铺代号本身带连字符(PUR--AE): 分段去空段后取第二段。"""
    name = (
        "PUR--AE-AE_库存状况报告_FBA Inventory Health Report_"
        "2026-11-01 00_00_00_2026-11-30 23_59_59_1796029042_29281.txt"
    )
    assert parse_filename(name) == ("AE", "2026-11-30")


def test_parse_filename_returns_none_when_unparseable() -> None:
    assert parse_filename("没有站点和日期.txt") is None
    assert parse_filename("NOSITE_库存状况报告_2026-11-26 23_59_59.txt") is None  # 无 - 分隔
    assert parse_filename("AME-US-NA_库存状况报告_无日期.txt") is None  # 无时间戳


# ------------------------------------------------------------------ 合并
def _run(src_dir: Path, out_dir: Path) -> RunContext:
    ctx = RunContext(
        run_id="test",
        app=APP,
        output_dir=out_dir,
        inputs={"input_dir": str(src_dir)},
        inputs_origin={},
        options={},
        emit=lambda event: None,
    )
    run(ctx)
    return ctx


def test_run_groups_by_site_and_date(tmp_path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    src.mkdir()
    out.mkdir()

    def write(name: str, rows: list[str]) -> None:
        (src / name).write_text("\n".join(["a\tb", *rows]) + "\n", encoding="utf-8")

    us1 = "AME-US-NA_库存状况报告_x_2026-10-28 00_00_00_2026-11-26 23_59_59_x.txt"
    us2 = "AVO-US-NA_库存状况报告_x_2026-10-28 00_00_00_2026-11-26 23_59_59_x.txt"
    es1 = "AVO-ES-EU_库存状况报告_x_2026-10-28 00_00_00_2026-11-26 23_59_59_x.txt"
    write(us1, ["1\tx", "2\ty"])
    write(us2, ["3\tz"])
    write(es1, ["4\tw"])

    ctx = _run(src, out)

    us_path = out / "fba_inventory US 2026-11-26.xlsx"
    es_path = out / "fba_inventory ES 2026-11-26.xlsx"
    assert us_path.exists()
    assert es_path.exists()

    df_us = pd.read_excel(us_path, engine="calamine")
    assert list(df_us.columns)[:2] == ["文件名", "a"]
    assert len(df_us) == 3  # 2 行 + 1 行
    assert set(df_us["文件名"]) == {us1, us2}

    df_es = pd.read_excel(es_path, engine="calamine")
    assert len(df_es) == 1
    assert df_es.iloc[0]["文件名"] == es1

    assert not (out / "fba_inventory US 2026-11-27.xlsx").exists()  # 不存在的组合不产出
