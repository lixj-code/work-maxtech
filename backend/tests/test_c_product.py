"""C类产品: 各站点库存表只取 MSKU/分类, 筛出分类含 C 的产品汇总成一张清单。"""

from __future__ import annotations

import pandas as pd
import pytest

from maxtech_backend.tools.c_product import pipeline
from maxtech_backend.utils.excel import ExcelTool

HEAD = ["品类", "SKU", "MSKU", "运营", "分类"]


def _write(folder, name: str, rows: list[list[object]]) -> None:
    path = folder / name
    frame = pd.DataFrame(rows, columns=HEAD)
    with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
        frame.to_excel(writer, sheet_name="库存监测", index=False)


@pytest.fixture()
def folder(tmp_path):
    # UK 文件先建, 产物里仍应 US 在前(站点顺序固定)
    _write(
        tmp_path,
        "UK库存-12.14.xlsx",
        [
            ["3C01-保护膜", "S-1", "UK-1", "姜敏敏", "CZ"],
            ["3C01-保护膜", "S-2", "UK-2", "姜敏敏", "BY"],
        ],
    )
    _write(
        tmp_path,
        "US1库存-12.15（汇总）.xlsx",
        [
            ["3C01-保护膜", "S-3", "US-1", "毛烨程", "CY"],
            ["3C01-保护膜", "S-4", "US-2", "毛烨程", "CX"],
            ["3C02-线材", "S-5", "US-3", "毛烨程", "N"],
            ["3C02-线材", "S-6", "  ", "毛烨程", "CZ"],
            ["3C02-线材", "S-7", "US-7", "毛烨程", None],
        ],
    )
    return tmp_path


def test_build_keeps_only_c_class(folder):
    result, stats, missing, failed = pipeline.build(folder)
    assert list(result.columns) == ["站点", "分类", "MSKU"]
    # CZ/CX/CY 留下; BY 与 N 被筛掉; MSKU 为空、分类为空的也丢掉
    assert result["MSKU"].tolist() == ["US-1", "US-2", "UK-1"]
    assert result["站点"].tolist() == ["US", "US", "UK"]
    assert result["分类"].tolist() == ["CY", "CX", "CZ"]
    assert not failed
    assert [info["站点"] for info in stats] == ["US", "UK"]
    assert missing  # 其余七个站点没文件, 只提示不报错


def test_stats_count_rows(folder):
    _, stats, _, _ = pipeline.build(folder)
    us = stats[0]
    assert us["原始行数"] == 5
    assert us["C类行数"] == 2
    assert us["空MSKU"] == 1


def test_site_order_and_output_name(folder):
    result, _, _, _ = pipeline.build(folder)
    assert result["站点"].drop_duplicates().tolist() == ["US", "UK"]
    assert pipeline.output_name().startswith("C类产品-")
    assert pipeline.output_name().endswith(".xlsx")


def test_missing_sheet_skips_site(folder):
    path = folder / "JP库存-12.7.xlsx"
    pd.DataFrame({"MSKU": ["JP-1"], "分类": ["CZ"]}).to_excel(
        path, sheet_name="别的表", index=False
    )
    result, stats, _, failed = pipeline.build(folder)
    assert [info["站点"] for info in stats] == ["US", "UK"]
    assert len(failed) == 1 and failed[0].startswith("JP库存-12.7.xlsx")
    assert "JP" not in result["站点"].tolist()


def test_missing_column_raises(folder):
    path = folder / "CA库存-12.14.xlsx"
    pd.DataFrame({"MSKU": ["CA-1"], "品类": ["3C01"]}).to_excel(
        path, sheet_name="库存监测", index=False
    )
    with pytest.raises(ValueError, match="缺少列"):
        pipeline.read_site(path)


def test_locate_skips_own_output(folder):
    (folder / "C类产品-2026.12.15.xlsx").write_bytes(b"")
    names = [path.name for path in pipeline.locate(folder)]
    assert names == ["US1库存-12.15（汇总）.xlsx", "UK库存-12.14.xlsx"]


def test_preflight_reports(folder):
    report = pipeline.preflight({"input_dir": str(folder)})
    assert report["ok"] is True
    assert report["sources"][0]["file_count"] == 2
    assert any("MX" in line for line in report["warnings"])

    missing_dir = pipeline.preflight({"input_dir": str(folder / "不存在")})
    assert missing_dir["ok"] is False


def test_output_roundtrip(tmp_path):
    frame = pd.DataFrame({"站点": ["US"], "分类": ["CZ"], "MSKU": ["M-1"]})
    path = tmp_path / "out.xlsx"
    path.write_bytes(ExcelTool.write({"c类产品汇总": frame}))
    with ExcelTool(path) as book:
        read = book.read_sheet("c类产品汇总")
    assert read["MSKU"].tolist() == ["M-1"]


class _Stage:
    def __init__(self, trace):
        self.trace = trace

    def progress(self, done, total, *, unit="file", detail=None):
        pass

    def done(self, detail=None):
        self.trace.append(("done", detail))

    def skip(self, reason):
        self.trace.append(("skip", reason))


class _Ctx:
    """最小 RunContext 替身: 只验证 run() 的阶段顺序、日志与产物。"""

    def __init__(self, input_dir):
        self.inputs = {"input_dir": str(input_dir)}
        self.output_dir = input_dir
        self.warnings: list[str] = []
        self.summary: dict = {}
        self.artifacts: dict = {}
        self.trace: list = []

    def stage(self, stage_id):
        self.trace.append(stage_id)
        return _Stage(self.trace)

    def log(self, text, level="info"):
        self.trace.append(("log", text))

    def warn(self, text):
        self.warnings.append(text)

    def raise_if_cancelled(self):
        pass

    def write_artifact(self, sheets, *, filename, description="", kind="result"):
        self.artifacts[filename] = dict(sheets)

    def set_summary(self, **kv):
        self.summary.update(kv)

    def add_summary_group(self, label, rows):
        pass


def test_run_end_to_end(folder):
    ctx = _Ctx(folder)
    pipeline.run(ctx)
    assert [item for item in ctx.trace if isinstance(item, str)] == ["locate", "read", "write"]
    assert list(ctx.artifacts) == [pipeline.output_name()]
    sheets = next(iter(ctx.artifacts.values()))
    assert list(sheets) == ["c类产品汇总"]
    assert sheets["c类产品汇总"]["MSKU"].tolist() == ["US-1", "US-2", "UK-1"]
    assert ctx.summary["C类行数"] == 3
    assert ctx.summary["站点数"] == 2
    assert any("AU" in line for line in ctx.warnings)
