"""应用: 领星 ERP 导出(多选下载源 → 只建任务 → 回任务卡片点「下载」)。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from lingxing_download import web_task
from maxtech_backend.specs import AppSpec, OutputSpec, RunActionSpec, SlotSpec, StageSpec


def _latest_manifest_artifact(run: dict[str, Any]) -> dict[str, Any] | None:
    for artifact in reversed(run.get("artifacts") or []):
        name = str(artifact.get("filename") or "")
        if name.startswith("tasks_") and name.endswith(".json") and artifact.get("path"):
            return artifact
    return None


def _download_inputs(run: dict[str, Any]) -> dict[str, Any] | None:
    """只要任务产出了含未下载项的清单, 卡片上就出现「下载」(含部分下载后的续传)。

    - 「只建任务」与「按清单下载」跑完都可能产最新清单; 按钮读取清单实际状态, 已全部下完则不出现。
    """
    if run.get("status") != "succeeded":
        return None
    artifact = _latest_manifest_artifact(run)
    if artifact is None:
        return None
    manifest = Path(str(artifact["path"]))
    counts = web_task.manifest_pending_counts(manifest)
    # 清单不存在/无法解析/为空/已全部下载 -> 不显示「下载」按钮
    if counts is None or counts[0] == 0:
        return None

    inputs = run.get("inputs") or {}
    return {
        "jobs": inputs.get("jobs") or inputs.get("job") or web_task.JOB_SALES_WEEK,
        "sites": inputs.get("sites") or web_task.DEFAULT_SITES,
        "sales_sites": inputs.get("sales_sites") or web_task.DEFAULT_SALES_STAT_SITES,
        "mode": web_task.MODE_DOWNLOAD,
        "browser": inputs.get("browser") or web_task.BROWSER_BACKSTAGE,
        "manifest": str(manifest),
    }


APP = AppSpec(
    id="lingxing_download",
    name="领星 ERP 导出",
    tagline="勾要下的分组(可多选) → 展开看会下哪些文件 → 建任务 → 生成好后点「下载」",
    description=(
        "**五个下载源可多选**: 一次浏览器会话里按顺序建完, 只登录一次; "
        "勾中后当场列出会产出哪些文件。\n\n"
        "**默认「只建任务」**: 拿到「任务名=编号」就退出, 生成好后回任务卡片点「下载」。"
        "浏览器默认后台运行不弹窗, 第一次登录或登录态失效会自动弹窗。"
    ),
    icon="download",
    order=6,
    slots=(
        SlotSpec(
            id="jobs",
            label="下载什么",
            kind="text",
            required=False,
            default=web_task.JOB_SALES_WEEK,
            hint="可多选: 销量对比-周 / 销量对比-月 / 运营表 / 关系表 / 销量统计",
        ),
        SlotSpec(
            id="sites",
            label="ASIN 站点",
            kind="text",
            required=False,
            default=web_task.DEFAULT_SITES,
            hint="只对「运营表」生效: US / JP / MX / AE / SA, 可多选; 每站导 ASIN + Listing",
        ),
        SlotSpec(
            id="sales_sites",
            label="销量统计站点",
            kind="text",
            required=False,
            default=web_task.DEFAULT_SALES_STAT_SITES,
            hint="只对「销量统计」生效: US / DE / AU, 可多选; 一个站点一个文件",
        ),
        SlotSpec(
            id="mode",
            label="运行方式",
            kind="select",
            required=False,
            default=web_task.MODE_SUBMIT,
            options=web_task.MODES,
            hint="只建任务=建完就走, 之后点「下载」; 一次跑完=等生成并下载, 20~45 分钟",
        ),
        SlotSpec(
            id="browser",
            label="浏览器",
            kind="select",
            required=False,
            default=web_task.BROWSER_BACKSTAGE,
            options=web_task.BROWSERS,
            hint="默认后台跑不弹窗; 第一次登录或想盯着看时改成「显示窗口」",
        ),
        SlotSpec(
            id="manifest",
            label="任务清单",
            kind="text",
            required=False,
            hint="只有「按清单下载」用得到: 由任务卡片上的「下载」按钮自动填",
        ),
    ),
    outputs=(
        OutputSpec(
            id="report",
            label="导出报告",
            filename_pattern="产品表现*.xlsx / Listing*.xlsx / 销量统计-*.xlsx",
            description="领星下载的原始报告, 文件名按任务配置和日期窗口生成",
        ),
        OutputSpec(
            id="manifest",
            label="任务清单",
            filename_pattern="tasks_*.json",
            kind="dump",
            description="任务名=编号清单; 「下载」按钮就是按它补下载",
        ),
    ),
    stages=(
        StageSpec("launch", "启动浏览器 / 登录", 5),
        StageSpec("snapshot", "记录导出中心已有编号", 5),
        StageSpec("submit", "创建导出任务", 25),
        StageSpec("generate", "等导出生成", 45),
        StageSpec("download", "下载报告", 20),
    ),
    input_example={
        "slot_values": {
            "jobs": f"{web_task.JOB_SALES_STAT},{web_task.JOB_OPS_TABLE}",
            "sites": web_task.DEFAULT_SITES,
            "sales_sites": web_task.DEFAULT_SALES_STAT_SITES,
            "mode": web_task.MODE_SUBMIT,
            "browser": web_task.BROWSER_BACKSTAGE,
        },
        "note": (
            "多选: 销量统计(US/DE/AU 各一份, MSKU 分列显示 按天 CNY, 5 天窗口)"
            " + 运营表(5 个站点各一份 ASIN 日数据, 外加各站点一份 Listing)"
        ),
    },
    output_example={
        "artifacts": [
            {
                "filename": "销量统计-MSKU-分列显示 按天 2026.12.01-2026.12.05 US.xlsx",
                "description": "销量统计 · 美国站",
                "sheets": [],
            },
            {
                "filename": "产品表现 ASIN 日 2026.11.06-2026.12.05 US.xlsx",
                "description": "运营表 · 美国站 30 天",
                "sheets": [],
            },
            {
                "filename": "Listing US.xlsx",
                "description": "运营表 · 美国站 Listing(按站点选国家导出)",
                "sheets": [],
            },
            {
                "filename": "tasks_20261207_092400.json",
                "description": "任务清单, 点「下载」时按它补",
                "sheets": [],
            },
        ],
        "note": "只建任务只落一份清单; 点「下载」后所有 xlsx 才落到同一个输出目录",
    },
    run=web_task.run,
    preflight=web_task.preflight,
    preview=web_task.plan_preview,
    run_actions=(
        RunActionSpec(
            id="download",
            label="下载",
            hint="按这份清单把已生成的报告下到同一个输出目录",
            build=_download_inputs,
        ),
    ),
    category="数据获取-领星",
    template="download",
    input_folder="",
    primary_slot="",
    output_dir_name="领星导出",
)
