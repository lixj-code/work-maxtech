"""运行链路验收应用: 不做业务, 只按阶段 sleep、记日志并写一个产物。"""

from __future__ import annotations

import time

import pandas as pd

from maxtech_backend.specs import AppSpec, OutputSpec, SlotSpec, StageSpec


def _run(ctx) -> None:
    options = ctx.options
    info_logs = max(0, int(options.get("info_logs") or 0))
    error_logs = max(0, int(options.get("error_logs") or 0))
    warn_logs = max(0, int(options.get("warn_logs") or 0))
    fail_at = str(options.get("fail_at") or "")
    sleep_sec = max(0.0, float(options.get("sleep_sec") or 0.0))

    prepare = ctx.stage("prepare")
    prepare.progress(0, 100, unit="%")
    for index in range(info_logs):
        ctx.log(f"smoke info {index + 1}")
    for index in range(error_logs):
        ctx.log(f"smoke error {index + 1}", level="error")
    for index in range(warn_logs):
        ctx.log(f"smoke warn {index + 1}", level="warn")
    if sleep_sec:
        time.sleep(sleep_sec / 2)
    ctx.raise_if_cancelled()
    if fail_at == "prepare":
        raise ValueError("smoke 在 prepare 阶段按配置失败")
    prepare.progress(100, 100, unit="%")
    prepare.done()

    process = ctx.stage("process")
    process.progress(0, 100, unit="%")
    if sleep_sec:
        time.sleep(sleep_sec / 2)
    ctx.raise_if_cancelled()
    if options.get("partial_fail"):
        partial = ctx.output_dir / "smoke_result.xlsx.partial"
        partial.write_bytes(b"half-written")
        raise ValueError("smoke 在产物写入中途按配置失败")
    if fail_at == "process":
        raise ValueError("smoke 在 process 阶段按配置失败")
    ctx.write_artifact(
        {"smoke": pd.DataFrame([{"status": "ok"}])},
        filename="smoke_result.xlsx",
        description="冒烟验收产物",
    )
    process.progress(100, 100, unit="%")
    process.done()


APP = AppSpec(
    id="smoke",
    name="运行链路冒烟",
    tagline="按阶段等待并写出验收产物",
    description="仅用于运行链路验收, 不做任何业务处理。",
    icon="🧪",
    order=999,
    slots=(
        SlotSpec(
            id="source_file",
            label="验收文件",
            kind="file",
            required=False,
            accept=(".xlsx", ".xls", ".csv"),
        ),
    ),
    outputs=(
        OutputSpec(
            id="result",
            label="验收产物",
            filename_pattern="smoke_result.xlsx",
            description="固定的一行状态表",
        ),
    ),
    stages=(
        StageSpec("prepare", "准备", 30),
        StageSpec("process", "处理并写出", 70),
    ),
    input_example={},
    output_example={},
    run=_run,
    output_dir_name="运行链路冒烟",
)
