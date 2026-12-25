"""端到端冒烟: 预检 → 建任务 → 等完成 → 校验产物。

用法: python tests/smoke.py [app_id]
默认 three_in_one,输入取 tests/fixtures。
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765/api"


def call(method: str, path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(
        BASE + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-Tool-Web": "1"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")
        raise SystemExit(f"{method} {path} -> {exc.code}\n{body}") from exc


def main() -> int:
    app_id = sys.argv[1] if len(sys.argv) > 1 else "three_in_one"
    fixtures = ROOT / "tests" / "fixtures"
    input_dir = sys.argv[2] if len(sys.argv) > 2 else str(fixtures)
    inputs = {"input_dir": input_dir}

    print(f"[1/4] 预检 {app_id}")
    pre = call("POST", "/runs/preflight", {"app_id": app_id, "inputs": inputs})
    print(f"      ok={pre.get('ok')} files={pre.get('estimate', {}).get('file_count')}")
    for check in pre.get("checks", []):
        print(f"      - {check.get('level')}: {check.get('message')}")
    for warning in pre.get("warnings", []):
        print(f"      ! {warning}")
    if not pre.get("ok"):
        raise SystemExit("预检不通过,停止")

    print(f"[2/4] 创建任务")
    run = call("POST", "/runs", {"app_id": app_id, "inputs": inputs})
    run_id = run["run_id"]
    print(f"      run_id={run_id} status={run['status']} output={run['output_dir']}")

    print("[3/4] 等待完成")
    deadline = time.time() + 180
    last = None
    while time.time() < deadline:
        current = call("GET", f"/runs/{run_id}")
        if current["status"] != last:
            print(f"      {current['status']} {current['progress']['percent']}%")
            last = current["status"]
        if current["status"] in ("succeeded", "failed", "canceled"):
            run = current
            break
        time.sleep(0.4)

    print(f"[4/4] 结果: {run['status']} 耗时 {run.get('elapsed_sec')}s")
    if run.get("error"):
        print(f"      error: {run['error'].get('message')}")
        if run["error"].get("detail"):
            print(run["error"]["detail"][:800])
    print(f"      summary: {run.get('summary')}")
    for artifact in run.get("artifacts", []):
        path = Path(artifact["path"])
        exists = path.exists()
        print(f"      artifact: {artifact['filename']} exists={exists} {artifact['size_bytes']}B")
        for sheet in artifact.get("sheets", []):
            print(f"        [{sheet['name']}] {sheet['rows']} 行 x {sheet['cols']} 列")
    for warning in run.get("warnings", []):
        print(f"      ! {warning}")
    print(f"      最后日志: {[log['text'] for log in run.get('logs', [])][-3:]}")
    return 0 if run["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
