"""运营表: 三组源文件按声明取列, 出「产品成本」「产品重量」「Listing」三张 sheet。"""

from __future__ import annotations

import pandas as pd
import pytest

from maxtech_backend.tools.operation_table import pipeline
from maxtech_backend.tools.operation_table.constants import SOURCES
from maxtech_backend.utils.excel import ExcelTool

LISTING_COLS = ["国家", "MSKU", "ASIN", "父ASIN", "店铺", "运费", "价格", "优惠价", "评分"]


def _write(tmp_path, name: str, sheets: dict[str, pd.DataFrame], *, start_row: int = 0) -> None:
    path = tmp_path / name
    with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
        for sheet, frame in sheets.items():
            # start_row > 0 用来模拟「库存报表」前 3 行是标题/汇总
            frame.to_excel(writer, sheet_name=sheet, index=False, startrow=start_row)


@pytest.fixture()
def folder(tmp_path):
    _write(
        tmp_path,
        "导出产品-按SKU-1.xlsx",
        {
            "产品": pd.DataFrame(
                {
                    "*SKU": ["A-1", "A-2", "A-2", " ", "B-1"],
                    "采购成本(CNY)": [10.0, 20.0, 20.0, 5.0, 30.0],
                }
            )
        },
    )
    _write(
        tmp_path,
        "2026年12月份仓库物料库存明细-12.7.xlsx",
        {
            "库存报表": pd.DataFrame(
                {"SKU": ["A-1", "A-2", "A-2", "C-1"], "产品重量(KG)": [0.5, 0.25, 0.25, 1.25]}
            )
        },
        start_row=3,
    )
    _write(
        tmp_path,
        "Listing US.xlsx",
        {
            "sheet1": pd.DataFrame(
                [
                    ["美国", "M-1", "B01", "P1", "T-US", 0, 9.99, 8.99, 4.5],
                    ["美国", "M-2", "B02", "", "T-US", 0, 12.99, 12.99, 4.0],
                    ["美国", "M-2", "B02", "", "T-US", 0, 12.99, 12.99, 4.0],
                ],
                columns=LISTING_COLS,
            )
        },
    )
    _write(
        tmp_path,
        "Listing JP.xlsx",
        {
            "sheet1": pd.DataFrame(
                [["日本", "M-3", "B03", "", "T-JP", 500, 1500, 1400, 4.2]],
                columns=LISTING_COLS,
            )
        },
    )
    return tmp_path


def test_build_three_sheets(folder):
    sheets, stats, missing = pipeline.build(folder)
    assert list(sheets) == ["产品成本", "产品重量", "Listing"]
    assert not missing

    assert stats[0]["原始行数"] == 5
    assert stats[0]["空值跳过"] == 1
    assert stats[0]["结果行数"] == 3

    cost = sheets["产品成本"]
    assert list(cost.columns) == ["SKU", "采购成本(CNY)"]
    assert cost["SKU"].tolist() == ["A-1", "A-2", "B-1"]

    weight = sheets["产品重量"]
    assert weight["产品重量(KG)"].tolist() == [0.5, 0.25, 1.25]


def test_listing_merges_sites(folder):
    sheets, stats, _ = pipeline.build(folder)
    listing = sheets["Listing"]
    assert list(listing.columns) == LISTING_COLS
    # 两个站点文件合并, 同主键(店铺+国家+MSKU)只留一条
    assert len(listing) == 3
    assert set(listing["国家"]) == {"美国", "日本"}
    info = stats[2]
    assert info["原始行数"] == 4
    assert info["重复"] == 1
    assert info["文件"].startswith("Listing JP.xlsx")


def test_listing_numeric_and_text(folder):
    _write(
        folder,
        "Listing SA.xlsx",
        {
            "sheet1": pd.DataFrame(
                [["沙特阿拉伯", "M-9", "B09", "", "URO-SA", 0, 32.5, 30.0, "--"]],
                columns=LISTING_COLS,
            )
        },
    )
    sheets, stats, _ = pipeline.build(folder)
    listing = sheets["Listing"].set_index("MSKU")
    assert listing.loc["M-1", "价格"] == pytest.approx(9.99)
    assert pd.isna(listing.loc["M-9", "评分"])  # "--" 转不成数值 -> 空
    assert stats[2]["非数值"] == 1


def test_latest_file_wins(folder):
    _write(
        folder,
        "导出产品-按SKU-2.xlsx",
        {"产品": pd.DataFrame({"*SKU": ["N-1"], "采购成本(CNY)": [99.0]})},
    )
    sheets, _, _ = pipeline.build(folder)
    assert sheets["产品成本"]["SKU"].tolist() == ["N-1"]


def test_conflict_keys_keep_first(folder):
    _write(
        folder,
        "2026年12月份仓库物料库存明细-12.8.xlsx",
        {"库存报表": pd.DataFrame({"SKU": ["A-1", "A-1"], "产品重量(KG)": [0.5, 0.6]})},
        start_row=3,
    )
    _, stats, _ = pipeline.build(folder)
    assert stats[1]["冲突"] == ["A-1"]


def test_missing_source_is_skipped(folder):
    (folder / "2026年12月份仓库物料库存明细-12.7.xlsx").unlink()
    (folder / "Listing JP.xlsx").unlink()
    (folder / "Listing US.xlsx").unlink()
    sheets, _, missing = pipeline.build(folder)
    assert list(sheets) == ["产品成本"]
    assert len(missing) == 2


def test_preflight_reports_missing(folder):
    report = pipeline.preflight({"input_dir": str(folder)})
    assert report["ok"] is True
    assert len(report["sources"]) == 3
    (folder / "Listing JP.xlsx").unlink()
    (folder / "Listing US.xlsx").unlink()
    report = pipeline.preflight({"input_dir": str(folder)})
    assert report["ok"] is False
    assert report["warnings"]


def test_sheet_or_column_missing_raises(folder):
    _write(
        folder, "导出产品-按SKU-3.xlsx", {"产品": pd.DataFrame({"SKU": ["X"], "采购成本": [1.0]})}
    )
    source = SOURCES[0]
    with pytest.raises(ValueError, match="缺少列"):
        pipeline.read_source(source, [folder / "导出产品-按SKU-3.xlsx"])


def test_output_roundtrip(tmp_path):
    frame = pd.DataFrame({"SKU": ["A"], "采购成本(CNY)": [1.5]})
    path = tmp_path / "out.xlsx"
    path.write_bytes(ExcelTool.write({"产品成本": frame}))
    with ExcelTool(path) as book:
        read = book.read_sheet("产品成本")
    assert read["采购成本(CNY)"].tolist() == [1.5]


class _Stage:
    def __init__(self, log):
        self.log = log

    def progress(self, done, total, *, unit="file", detail=None):
        pass

    def done(self, detail=None):
        self.log.append(("done", detail))

    def skip(self, reason):
        self.log.append(("skip", reason))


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
    assert set(sheets) == {"产品成本", "产品重量", "Listing"}
    assert ctx.summary["产品成本行数"] == 3
    assert ctx.summary["Listing行数"] == 3
