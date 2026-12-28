# ruff: noqa: E501
"""F9 对拍回归测试: 固化「不依赖外部真实大表、用合成 fixture 快速跑通」的新旧逐格对拍。

只依赖 pytest + 新仓 backend 依赖, 不启动 FastAPI 服务; 需要老仓目录 ``D:\\lixingjun\\maxtexh自动化``
存在(不存在时对拍参数化用例自动 skip, 比对器自测仍然运行)。
"""

from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
import pytest
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from parity_cases import CASES, build_three_in_one  # noqa: E402
from run_parity import compare_output_dirs, run_case  # noqa: E402

OLD_ROOT = Path(r"D:\lixingjun\maxtexh自动化")


# ------------------------------------------------------------------ 1. 比对器自测(不依赖老仓)
def test_comparator_catches_value_formula_fill_comment_number_format(tmp_path: Path) -> None:
    """证明比对器不是「永远返回空差异」: 5 类差异都要被抓到, 完全一致则 0 差异。"""
    dir_a, dir_b = tmp_path / "a", tmp_path / "b"
    dir_a.mkdir()
    dir_b.mkdir()

    def build(path: Path, *, mutate: bool) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "结果"
        ws["A1"] = 2 if mutate else 1
        ws["B1"] = "=A1+2" if mutate else "=A1+1"
        ws["C1"].fill = PatternFill(
            "solid", start_color="FFFF0000" if mutate else "FFFFFF00", end_color="FFFFFFFF"
        )
        ws["D1"].comment = Comment("改了批注" if mutate else "原批注", "测试")
        ws["E1"] = 1.25
        ws["E1"].number_format = "0.0" if mutate else "0.00"
        wb.save(path)

    build(dir_a / "out.xlsx", mutate=False)
    build(dir_b / "out.xlsx", mutate=False)
    diffs_same, _ = compare_output_dirs(dir_a, dir_b, "selftest", "same")
    assert diffs_same == []

    build(dir_b / "out.xlsx", mutate=True)
    diffs_diff, _ = compare_output_dirs(dir_a, dir_b, "selftest", "diff")
    types = {d["diff_type"] for d in diffs_diff}
    assert {"值差异", "公式差异", "填充色差异", "批注差异", "数字格式差异"} <= types


def test_comparator_catches_sheet_order_and_missing_file(tmp_path: Path) -> None:
    for sub, sheets, fname in (("a", ["S1", "S2"], "1.xlsx"), ("b", ["S2", "S1"], "1.xlsx")):
        d = tmp_path / sub
        d.mkdir()
        wb = openpyxl.Workbook()
        wb.active.title = sheets[0]
        wb.create_sheet(sheets[1])
        wb.save(d / fname)
    # 第二个文件只在 A 侧
    wb2 = openpyxl.Workbook()
    wb2.save(tmp_path / "a" / "extra.xlsx")

    diffs, _ = compare_output_dirs(tmp_path / "a", tmp_path / "b", "selftest", "order")
    types = {d["diff_type"] for d in diffs}
    assert "sheet列表或顺序差异" in types
    assert "缺失文件" in types


def test_three_in_one_new_side_fast_smoke(tmp_path: Path) -> None:
    """只测新侧(完全不依赖老仓), 保证无老仓机器上也有对拍相关 pytest 在跑。"""
    from maxtech_backend.apps import three_in_one
    from maxtech_backend.execution import RunContext
    from maxtech_backend.inputs import resolve_inputs

    inputs = build_three_in_one(tmp_path)
    resolved, origin, _ = resolve_inputs(three_in_one.APP, inputs, workspace_root=tmp_path)
    out = tmp_path / "out"
    ctx = RunContext(
        run_id="f9-smoke",
        app=three_in_one.APP,
        output_dir=out,
        inputs=resolved,
        inputs_origin=origin,
        options={},
        emit=lambda _e: None,
    )
    three_in_one.APP.run(ctx)
    files = list(out.glob("*.xlsx"))
    assert len(files) == 1  # 指定 source_file 时只处理该文件
    # 验证产物非空
    for f in files:
        wb = openpyxl.load_workbook(f)
        assert wb.sheetnames


# ------------------------------------------------------------------ 2. 老侧 vs 新侧逐格对拍(全部走合成小输入)
@pytest.mark.skipif(not OLD_ROOT.is_dir(), reason="老项目目录 D:\\lixingjun\\maxtexh自动化 不存在")
@pytest.mark.parametrize("case", CASES, ids=[c["case_id"] for c in CASES])
def test_f9_old_vs_new_parity(tmp_path: Path, case: dict) -> None:
    result = run_case(case, tmp_path / "work")
    if result["run_failed"]:
        sides = result["sides"]
        detail = {
            side: (m.get("error"), (m.get("stderr_tail") or "")[-600:])
            for side, m in sides.items()
            if m.get("status") != "succeeded"
        }
        pytest.fail(f"{case['case_id']} 子进程运行失败: {detail}")
    assert result["diffs"] == [], (
        f"{case['case_id']} 发现 {len(result['diffs'])} 条差异, 前 5 条: {result['diffs'][:5]}"
    )
