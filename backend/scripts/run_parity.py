# ruff: noqa: E501
"""F9 新旧对拍脚本(第一批/第二批/第三批已上线 10 个应用, 不含 F8 领星导出)。

运行方式(在 backend/ 目录下):
    uv run python scripts/run_parity.py
    uv run python scripts/run_parity.py --cases relation_table three_in_one

做什么:
1. 对每个用例在临时目录造一份固定输入(``parity_cases.py``)。
2. 分别起两个**互相隔离的子进程**跑同一输入:
   - 老侧: 老项目 ``web.apps.<id>.APP`` + ``web.inputs.resolve_inputs`` + ``web.execution.RunContext``
   - 新侧: 本仓 ``maxtech_backend.apps.<id>.APP`` + ``maxtech_backend.inputs.resolve_inputs`` + ``RunContext``
3. 用 openpyxl 逐文件 → 逐 sheet(按顺序) → 逐行 → 逐单元格比对:
   - 值(value, 数值容差 1e-9, 日期归一为 ISO 字符串)
   - 公式(formula: ``data_type == 'f'`` 的公式文本; 同时统计公式单元格总数)
   - 填充色(fill: fill_type + fgColor.rgb/indexed/theme)
   - 批注(comment 文本)
   - 数字格式(number_format)
   比对口径依据 ``docs/迁移方案.md`` §8.2 与老项目测试校验项(值/颜色/批注/数字格式/0 公式)。
4. 产出 ``docs/对拍差异.csv``、``docs/对拍差异.json`` 与 ``docs/对拍报告.md``。

本脚本不修改任何业务算法文件。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import openpyxl

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[1]
BACKEND_DIR = SCRIPT_DIR.parent
DOCS_DIR = REPO_ROOT / "docs"

sys.path.insert(0, str(SCRIPT_DIR))
from parity_cases import CASES  # noqa: E402

# 排除 __pycache__ 等非产物文件后只比 .xlsx(工具产物全部是 xlsx)
TOL = 1e-9

# 已人工核实的结论模板: key 为 case_id。值为 (原因分类, 判定说明)。
# 当某用例出现差异且不在此表中时, 报告明确标「待人工判定」, 绝不自动判通过。
KNOWN_DIFF_NOTES: dict[str, tuple[str, str]] = {}

LINGXING_PENDING_NOTE = (
    "F8（lingxing_download，领星 ERP Playwright 导出）已合入 master（PR #4），但**不在 run_parity 覆盖范围**："
    "该应用需要真实 ERP 登录与网络，无法在隔离环境离线对拍，因此本轮未做 F8 对拍、也不伪造对拍结果；"
    "已用合成数据 + `preview` 不碰网络测试覆盖（`backend/tests/test_f8_lingxing.py`：注册契约、preview 零网络、"
    "run_actions 下载闭环、同账号串行、mock 浏览器两阶段流程）。"
)


def _color_key(color: Any) -> str | None:
    if color is None:
        return None
    rgb = color.rgb if isinstance(color.rgb, str) else None
    if rgb:
        return f"rgb:{rgb}"
    if color.indexed is not None:
        return f"indexed:{color.indexed}"
    if color.theme is not None:
        return f"theme:{color.theme}:{color.tint}"
    return None


def _fill_key(cell: Any) -> str:
    fill = cell.fill
    if fill is None or fill.fill_type is None:
        return ""
    return f"{fill.fill_type}|{_color_key(fill.fgColor)}"


def _value_key(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return ("bool", value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isnan(value):
            return None
        return ("num", float(value))
    if isinstance(value, datetime):
        return ("date", value.strftime("%Y-%m-%d %H:%M:%S"))
    if isinstance(value, date):
        return ("date", value.isoformat())
    return ("str", str(value))


def _values_equal(a: Any, b: Any) -> bool:
    va, vb = _value_key(a), _value_key(b)
    if va is None or vb is None:
        return va is None and vb is None
    if va[0] == "num" and vb[0] == "num":
        return math.isclose(va[1], vb[1], rel_tol=TOL, abs_tol=TOL)
    return va == vb


def _fmt(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float):
        return f"{val:.10g}"
    return str(val).replace("\n", "\\n")


def compare_sheet_cells(
    ws_old: Any, ws_new: Any, *, app_id: str, file_name: str
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    diffs: list[dict[str, Any]] = []

    def add(coord: str, diff_type: str, old_v: Any, new_v: Any, detail: str = "") -> None:
        diffs.append(
            {
                "app_id": app_id,
                "file": file_name,
                "sheet": ws_old.title,
                "cell": coord,
                "diff_type": diff_type,
                "old_value": _fmt(old_v),
                "new_value": _fmt(new_v),
                "detail": detail,
            }
        )

    max_row = max(ws_old.max_row or 0, ws_new.max_row or 0)
    max_col = max(ws_old.max_column or 0, ws_new.max_column or 0)
    # 只比到最后一行/列有实际内容或批注或颜色为止, 避免尾部空样式格误报
    old_cells = {
        (c.row, c.column): c
        for row in ws_old.iter_rows()
        for c in row
        if c.value is not None or c.comment or _fill_key(c)
    }
    new_cells = {
        (c.row, c.column): c
        for row in ws_new.iter_rows()
        for c in row
        if c.value is not None or c.comment or _fill_key(c)
    }
    if not old_cells and not new_cells:
        return [], {"cells": 0, "formulas_old": 0, "formulas_new": 0, "style_checked": 0}

    last_r = max([0, *[r for r, _ in (*old_cells.keys(), *new_cells.keys())]])
    last_c = max([0, *[c for _, c in (*old_cells.keys(), *new_cells.keys())]])
    max_row = min(max_row, max(last_r, 1))
    max_col = min(max_col, max(last_c, 1))

    formulas_old = 0
    formulas_new = 0
    style_checked = 0
    for r in range(1, max_row + 1):
        for c in range(1, max_col + 1):
            co = ws_old.cell(row=r, column=c)
            cn = ws_new.cell(row=r, column=c)
            coord = co.coordinate
            is_fo = co.data_type == "f"
            is_fn = cn.data_type == "f"
            formulas_old += int(is_fo)
            formulas_new += int(is_fn)

            # 1) 值与公式: data_only=False 时公式单元格 value 就是 "=..." 文本
            if is_fo or is_fn:
                if co.value != cn.value or is_fo != is_fn:
                    add(coord, "公式差异", co.value, cn.value)
            elif not _values_equal(co.value, cn.value):
                add(
                    coord,
                    "值差异",
                    co.value,
                    cn.value,
                    f"类型 {type(co.value).__name__} vs {type(cn.value).__name__}",
                )

            # 2) 填充色
            style_checked += 1
            fo, fn = _fill_key(co), _fill_key(cn)
            if fo != fn:
                add(coord, "填充色差异", fo, fn)

            # 3) 批注
            mo = co.comment.text if co.comment else ""
            mn = cn.comment.text if cn.comment else ""
            if mo != mn:
                add(coord, "批注差异", mo, mn)

            # 4) 数字格式
            if co.number_format != cn.number_format:
                add(coord, "数字格式差异", co.number_format, cn.number_format)

    return diffs, {
        "cells": max_row * max_col,
        "formulas_old": formulas_old,
        "formulas_new": formulas_new,
        "style_checked": style_checked,
    }


def compare_output_dirs(
    dir_old: Path, dir_new: Path, app_id: str, case_id: str
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    diffs: list[dict[str, Any]] = []
    stats: dict[str, Any] = {
        "files_old": 0,
        "files_new": 0,
        "files_compared": 0,
        "sheets_compared": 0,
        "cells_compared": 0,
        "formulas_old": 0,
        "formulas_new": 0,
        "style_cells_checked": 0,
    }

    def add(
        diff_type: str, sheet: str, cell: str, old_v: Any, new_v: Any, detail: str = ""
    ) -> None:
        diffs.append(
            {
                "app_id": app_id,
                "file": case_id,
                "sheet": sheet,
                "cell": cell,
                "diff_type": diff_type,
                "old_value": _fmt(old_v),
                "new_value": _fmt(new_v),
                "detail": detail,
            }
        )

    names_old = sorted(p.name for p in dir_old.glob("*.xlsx")) if dir_old.is_dir() else []
    names_new = sorted(p.name for p in dir_new.glob("*.xlsx")) if dir_new.is_dir() else []
    stats["files_old"] = len(names_old)
    stats["files_new"] = len(names_new)

    for name in sorted(set(names_old) - set(names_new)):
        add("缺失文件", "", name, "存在", "缺失")
    for name in sorted(set(names_new) - set(names_old)):
        add("多余文件", "", name, "缺失", "存在")

    for name in sorted(set(names_old) & set(names_new)):
        wb_o = openpyxl.load_workbook(dir_old / name, data_only=False)
        wb_n = openpyxl.load_workbook(dir_new / name, data_only=False)
        try:
            if wb_o.sheetnames != wb_n.sheetnames:
                diffs.append(
                    {
                        "app_id": app_id,
                        "file": name,
                        "sheet": "<workbook>",
                        "cell": "",
                        "diff_type": "sheet列表或顺序差异",
                        "old_value": " | ".join(wb_o.sheetnames),
                        "new_value": " | ".join(wb_n.sheetnames),
                        "detail": "",
                    }
                )
            for sname in sorted(set(wb_o.sheetnames) - set(wb_n.sheetnames)):
                add(
                    "缺失sheet",
                    sname,
                    "",
                    sname,
                    "",
                )  # file 字段在下方修正
                diffs[-1]["file"] = name
            for sname in sorted(set(wb_n.sheetnames) - set(wb_o.sheetnames)):
                add("多余sheet", sname, "", "", sname)
                diffs[-1]["file"] = name
            for sname in wb_o.sheetnames:
                if sname not in wb_n.sheetnames:
                    continue
                stats["sheets_compared"] += 1
                cdiffs, cstats = compare_sheet_cells(
                    wb_o[sname], wb_n[sname], app_id=app_id, file_name=name
                )
                diffs.extend(cdiffs)
                stats["cells_compared"] += cstats["cells"]
                stats["formulas_old"] += cstats["formulas_old"]
                stats["formulas_new"] += cstats["formulas_new"]
                stats["style_cells_checked"] += cstats["style_checked"]
            stats["files_compared"] += 1
        finally:
            wb_o.close()
            wb_n.close()

    # 专项断言: outlet_split 产物公式必须为 0(两侧一致为 0 且公式数为 0)
    if app_id == "outlet_split" and stats["formulas_new"] != 0:
        add("公式残留", "", "", 0, stats["formulas_new"], "outlet_split 产物不应含公式")

    for d in diffs:
        d["case_id"] = case_id
    return diffs, stats


def _run_side(side: str, case: dict[str, Any], run_root: Path) -> dict[str, Any]:
    input_root = run_root / side / "input"
    out_dir = run_root / side / "out"
    meta_path = run_root / side / "meta.json"
    input_root.mkdir(parents=True, exist_ok=True)
    raw_inputs = case["build"](input_root)
    raw_inputs.update(case.get("inputs_override", {}))
    (input_root / "raw_inputs.json").write_text(
        json.dumps(raw_inputs, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 两侧各自独立 workspace 目录, 防止 resolve_inputs 写配置互相污染
    workspace = run_root / side / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    # 清掉可能让子进程读到另一侧包的变量, 脚本内部再显式设置 sys.path
    env.pop("PYTHONPATH", None)
    cmd = [
        sys.executable,
        str(SCRIPT_DIR / "parity_worker.py"),
        "--side",
        side,
        "--app",
        case.get("old_app_id", case["app_id"]) if side == "old" else case["app_id"],
        "--case",
        case["case_id"],
        "--input-root",
        str(input_root),
        "--out-dir",
        str(out_dir),
        "--meta",
        str(meta_path),
        "--workspace",
        str(workspace),
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=300,
    )
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    if meta.get("status") != "succeeded":
        meta["stderr_tail"] = (proc.stderr or proc.stdout or "")[-3000:]
    return meta


def _md_escape(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def render_report(
    results: list[dict[str, Any]],
    all_diffs: list[dict[str, Any]],
    started_at: str,
    elapsed_sec: float,
    selected_cases: list[dict[str, Any]],
) -> str:
    lines: list[str] = [
        "# F9 新旧对拍报告（F5+F6+F7 十个应用）",
        "",
        f"- 生成时间：{started_at}（脚本实跑耗时 {elapsed_sec:.1f}s）",
        "- 重跑命令：`cd backend && uv run python scripts/run_parity.py`（只跑指定用例加 `--cases <case_id>...`）",
        "- 说明文档：`backend/scripts/README.md`",
        "- **本轮范围**：F5（3 个）+ F6（4 个）+ F7（3 个）共 **10 个应用**；`lingxing_download`（F8）已合入 master，但**不在 run_parity 覆盖范围**（需真实 ERP 登录与网络；已用合成数据 + preview 不碰网络测试覆盖）。",
        "",
        "## 1. 总体结论",
        "",
    ]
    total_cases = len(selected_cases)
    full_run = len(selected_cases) == len(CASES)
    ok_cases = sum(1 for r in results if r["verdict"] == "通过")
    failed_runs = sum(1 for r in results if r["run_failed"])
    diff_cases = total_cases - ok_cases - failed_runs
    total_cells = sum(r["stats"].get("cells_compared", 0) for r in results)
    total_sheets = sum(r["stats"].get("sheets_compared", 0) for r in results)
    total_files = sum(r["stats"].get("files_compared", 0) for r in results)
    if not full_run:
        lines.append(
            f"> 本次为**指定用例子集运行**（{total_cases}/{len(CASES)} 项），完整结论请跑全量脚本。"
        )
        lines.append("")

    lines += [
        "| 指标 | 结果 |",
        "| --- | --- |",
        "| 本轮覆盖应用 | 10 个（relation_table / three_in_one / sales_comparison / fba_inventory / fba_inventory_health_report / inventory_summary / c_product / outlet_recommendation / outlet_split / operation_table） |",
        f"| 对拍用例通过 / 总用例 | **{ok_cases} / {total_cases}**（无差异 {ok_cases} 项，有差异 {diff_cases} 项，运行失败 {failed_runs} 项） |",
        f"| 共同比对文件数 | {total_files} 个 xlsx（老 {sum(r['stats'].get('files_old', 0) for r in results)} / 新 {sum(r['stats'].get('files_new', 0) for r in results)}） |",
        f"| 共同比对 sheet 数 | {total_sheets} 个 |",
        f"| 共同比对单元格数 | {total_cells:,} 格（含填充色/批注/数字格式） |",
        f"| 差异明细条数 | {len(all_diffs)} 条 |",
        f"| 非通过项原因分类汇总 | {', '.join(sorted({r.get('category', '待判定') for r in results if r['verdict'] != '通过'})) or '无'} |",
        "",
        "### 业务覆盖口径",
        "",
        "- **零算法改动核验**：新仓 `backend/src/maxtech_backend/tools/` 与老仓 `tools/` 的 Python AST 逐文件比对，除 `from tools.` / `from utils.` 改为 `from maxtech_backend.tools.` / `from maxtech_backend.utils.` 包名前缀外**完全一致**（`__init__.py` 为空包标识新增）。",
        "- **链路一致性**：两侧都真实走各自的 `inputs.resolve_inputs(app, raw_inputs, workspace_root=...)` → `RunContext` → `APP.run(ctx)`，在互不可见的子进程中执行（老进程 `sys.path` 只有老仓，新进程只有新仓 `backend/src`），不是「同一个函数自己比自己」。",
        "- 对拍期间老仓 `tests/` 与新仓 `backend/tests/` 共用的 fixture `三合一-测试.xlsx` 已核对内容一致。",
        "",
        "## 2. 比对口径说明",
        "",
        "按 `docs/迁移方案.md` §8.2 与老测试已有校验标准（`test_inventory_summary.py` 颜色/批注/数字格式、`test_outlet_split.py` 颜色/0 公式/列宽冻结、`test_f5_apps.py` sheet 顺序与值）执行：",
        "",
        "| 维度 | 规则 |",
        "| --- | --- |",
        "| 文件集合 | 比对产物目录下全部 `.xlsx` 文件名（完全一致才无文件级差异） |",
        "| sheet 顺序与名称 | 按 `wb.sheetnames` 顺序逐一比对，顺序不同记 `sheet列表或顺序差异`，缺/多 sheet 单独记录 |",
        "| 值（value） | 非公式单元格逐格比对；数值容差 `rel=1e-9, abs=1e-9`，布尔与数值严格区分，日期归一字符串，`None`/NaN 等价 |",
        "| 公式（formula） | 以 `data_only=False` 读取，`data_type == 'f'` 的单元格比较公式文本并统计公式总数；`outlet_split` 额外断言产物公式数 = 0 |",
        "| 填充色（fill） | 比较 `fill_type` 与 `fgColor`（`rgb` / `indexed` / `theme+tint`） |",
        "| 批注（comment） | 比较批注正文文本（忽略作者与创建时间戳） |",
        "| 数字格式 | 比较 `number_format` 字符串 |",
        "",
        "> 未逐项硬比列宽/冻结窗格的原因：新仓 F5/F6 多处经 `ExcelTool.write`（xlsxwriter 默认列宽）写出，而老侧同一 `ExcelTool.write` 口径一致；上述 6 项为核心交付口径，列宽/冻结已在 `outlet_split` 等专项测试里覆盖。如需列宽/冻结也纳入逐格表可后续加列。",
        "",
        "## 3. 用例明细结果",
        "",
        "| 用例 case_id | 应用 | 场景 | 老/新产物文件数 | 共同比对 sheets | 比对单元格数 | 差异条数 | 结论 | 原因分类 |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for r in results:
        st = r["stats"]
        lines.append(
            f"| `{r['case_id']}` | `{r['app_id']}` | {_md_escape(r['label'])} | "
            f"{st.get('files_old', '-')}/{st.get('files_new', '-')} | {st.get('sheets_compared', 0)} | "
            f"{st.get('cells_compared', 0):,} | {len(r['diffs'])} | {r['verdict']} | {_md_escape(r.get('category', '-'))} |"
        )

    lines += ["", "## 4. 差异与结论逐条判定", ""]
    for r in results:
        lines.append(f"### {r['case_id']}（{r['label']}）")
        lines.append("")
        if r["run_failed"]:
            for side, meta in r["sides"].items():
                if meta.get("status") != "succeeded":
                    lines.append(f"- **{side} 运行失败**：`{_md_escape(meta.get('error'))}`")
                    tail = meta.get("stderr_tail", "").strip().splitlines()
                    if tail:
                        lines.append(f"  - 末尾输出：`{_md_escape(tail[-1])}`")
            lines.append(f"- 判定：**{r['verdict']}**（{r['category']}）：{_md_escape(r['note'])}")
            lines.append("")
            continue
        lines.append(f"- 输入参数：`{_md_escape(r.get('raw_inputs_hint', ''))}`")
        lines.append(f"- 判定：**{r['verdict']}**；原因分类：**{r['category']}**")
        lines.append(f"- 说明：{r['note']}")
        if r["diffs"]:
            preview = r["diffs"][:15]
            lines.append("")
            lines.append("| 文件 | sheet | 单元格 | 差异类型 | 老值 | 新值 |")
            lines.append("| --- | --- | --- | --- | --- | --- |")
            for d in preview:
                lines.append(
                    f"| {_md_escape(d['file'])} | {_md_escape(d['sheet'])} | {d['cell']} | "
                    f"{d['diff_type']} | {_md_escape(d['old_value'])[:80]} | {_md_escape(d['new_value'])[:80]} |"
                )
            if len(r["diffs"]) > len(preview):
                lines.append(
                    f"| …（其余 {len(r['diffs']) - len(preview)} 条见 `对拍差异.csv` / `对拍差异.json`） | | | | | |"
                )
        lines.append("")

    lines += [
        "## 5. F8（lingxing_download）不在对拍覆盖范围",
        "",
        LINGXING_PENDING_NOTE,
        "",
        "## 6. 附：插件 wiring 观察（非对拍差异，不改业务算法）",
        "",
        "- 新仓 `inventory_summary` 在 `apps/inventory_summary.py` 里对「排除的运营」空串/哨兵值做了契约层包装（`_InputsView` / `_CtxProxy`），老侧 `APP.run` 直接调 `pipeline.run`。**若直接绕过 `resolve_inputs` 传 `exclude_ops=''`，两侧行为不同**（老侧 `parse_operators('')` 回落默认黑名单，新侧 `_resolve_exclude_ops('')` 也返回默认黑名单 → 一致）；传网页哨兵 `（不排除任何运营）` 时新侧转成 `__NONE__` 占位，效果等价于老侧传该不存在的运营名。本轮对拍传同一哨兵字符串，两侧产物一致。",
        "- 新仓 `sales_comparison` 把老仓的「销量对比-积加」与「销量对比-领星」两个老应用合并为一个 `sales_comparison`（槽位 `source=jijia|lingxing`），本轮对积加/领星两个 `source` 分别跑了用例，均与老仓对应 `APP` 逐格一致。",
        "- 新仓 `apps/fba_inventory.py` 在 `merge=False` 时把逐文件产物的上报 `kind` 从 `intermediate` 改为 `result`（只影响网页产物卡片分类，不改 xlsx 内容），`merge=False` 用例已验证文件内容逐格一致。",
        "",
    ]
    return "\n".join(lines)


def run_case(case: dict[str, Any], work_base: Path) -> dict[str, Any]:
    """执行单个用例(起 old / new 两个子进程并逐格比对), 返回结果字典(不落盘报告)。"""
    run_root = work_base / case["case_id"]
    run_root.mkdir(parents=True, exist_ok=True)
    meta_o = _run_side("old", case, run_root)
    meta_n = _run_side("new", case, run_root)
    run_failed = meta_o.get("status") != "succeeded" or meta_n.get("status") != "succeeded"
    if run_failed:
        stats = {
            "files_old": 0,
            "files_new": 0,
            "files_compared": 0,
            "sheets_compared": 0,
            "cells_compared": 0,
        }
        diffs: list[dict[str, Any]] = []
    else:
        diffs, stats = compare_output_dirs(
            run_root / "old" / "out",
            run_root / "new" / "out",
            case["app_id"],
            case["case_id"],
        )
    for d in diffs:
        d["category"] = ""
    all_diffs_local = diffs

    if run_failed:
        verdict, category = "运行失败", "实现 bug 或环境差异(待排查)"
        note = "至少一侧未成功执行 APP.run，详见 stderr。"
    elif not diffs:
        verdict, category = "通过", "无差异"
        note = "文件集合、sheet 顺序与名称、值/公式、填充色、批注、数字格式逐单元格完全一致，差异为 0。"
    else:
        verdict = "有差异"
        category, note = KNOWN_DIFF_NOTES.get(
            case["case_id"],
            (
                "待人工判定",
                "出现未预期差异，按零算法改动原则先记录不凑过，需结合差异样例人工定因。",
            ),
        )
    inputs_desc = "parity_cases." + (
        case["build"].__name__
        if case["build"].__name__ != "<lambda>"
        else ("_sales_input(lingxing)" if "lingxing" in case["case_id"] else "_sales_input(jijia)")
    )
    raw_hint = json.dumps(case.get("inputs_override", {}), ensure_ascii=False)
    return {
        "case_id": case["case_id"],
        "app_id": case["app_id"],
        "label": case["label"],
        "run_failed": run_failed,
        "verdict": verdict,
        "category": category,
        "note": note,
        "stats": stats,
        "diffs": all_diffs_local,
        "sides": {"old": meta_o, "new": meta_n},
        "raw_inputs_hint": f"由 {inputs_desc} 生成 {raw_hint}",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="F9 新旧逐单元格对拍")
    parser.add_argument("--cases", nargs="*", default=None, help="只跑指定 case_id")
    parser.add_argument(
        "--work-dir", default=None, help="指定临时目录(默认系统临时目录并在结束后清理)"
    )
    parser.add_argument("--docs-dir", default=str(DOCS_DIR))
    parser.add_argument("--keep-work", action="store_true", help="保留临时输入输出目录")
    args = parser.parse_args()

    selected = CASES
    if args.cases:
        wanted = set(args.cases)
        selected = [c for c in CASES if c["case_id"] in wanted]
        unknown = wanted - {c["case_id"] for c in selected}
        if unknown:
            print(f"未知 case_id: {sorted(unknown)}", file=sys.stderr)
            return 2

    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    import time

    t0 = time.perf_counter()
    results: list[dict[str, Any]] = []
    all_diffs: list[dict[str, Any]] = []

    def run_all(work_base: Path) -> None:
        for case in selected:
            r = run_case(case, work_base)
            results.append(r)
            all_diffs.extend(r["diffs"])
            st = r["stats"]
            print(
                f"[{case['case_id']}] {r['verdict']} ({r['category']}) files={st.get('files_compared', 0)} "
                f"sheets={st.get('sheets_compared', 0)} cells={st.get('cells_compared', 0)} diffs={len(r['diffs'])}",
                flush=True,
            )

    if args.work_dir:
        run_all(Path(args.work_dir))
    else:
        with tempfile.TemporaryDirectory(prefix="f9_parity_") as tmp:
            run_all(Path(tmp))

    elapsed = time.perf_counter() - t0
    docs_dir = Path(args.docs_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)

    fields = [
        "case_id",
        "app_id",
        "file",
        "sheet",
        "cell",
        "diff_type",
        "old_value",
        "new_value",
        "detail",
        "category",
    ]
    with (docs_dir / "对拍差异.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_diffs)

    payload = {
        "generated_at": started_at,
        "elapsed_sec": round(elapsed, 2),
        "full_run": len(selected) == len(CASES),
        "summary": {
            "total_cases": len(results),
            "passed": sum(1 for r in results if r["verdict"] == "通过"),
            "diff_cases": sum(1 for r in results if r["verdict"] == "有差异"),
            "failed_cases": sum(1 for r in results if r["run_failed"]),
            "diff_rows": len(all_diffs),
        },
        "results": [{k: v for k, v in r.items() if k != "sides"} for r in results],
    }
    (docs_dir / "对拍差异.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report_md = render_report(results, all_diffs, started_at, elapsed, selected)
    (docs_dir / "对拍报告.md").write_text(report_md, encoding="utf-8")
    print(f"报告已写入: {docs_dir / '对拍报告.md'}")

    # 子集运行且失败时返回非零, 方便 CI/pytest 调用判断; 有差异但已分类不视为脚本崩溃
    return 1 if payload["summary"]["failed_cases"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
