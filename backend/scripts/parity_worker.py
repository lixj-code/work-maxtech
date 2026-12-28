# ruff: noqa: E501
"""F9 对拍子进程 worker: 在独立进程里只加载「老项目」或「新项目」一侧的应用并运行。

用法::
    python parity_worker.py --side old --app relation_table --input-dir ... --out-dir ... --meta meta.json
    python parity_worker.py --side new --app relation_table --input-dir ... --out-dir ... --meta meta.json

隔离原则:
- ``old`` 侧只把老项目根目录放进 ``sys.path``, import ``web.apps.<id>`` / ``web.execution`` / ``web.inputs``
  与 ``tools.*``; 绝不 import ``maxtech_backend``。
- ``new`` 侧只加载本仓 ``maxtech_backend`` (``backend/src``), import ``maxtech_backend.apps.*``;
  绝不 import 老仓 ``web`` / ``tools``。
- 两侧都走真实链路: ``inputs_mod.resolve_inputs(app, raw_inputs, workspace_root=...)`` 解析槽位 →
  构造真实 ``RunContext`` → ``app.run(ctx)`` → 把 ``output_dir`` 下的 xlsx 清单写进 ``meta.json``。
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import sys
import traceback
from pathlib import Path

OLD_PROJECT_ROOT = Path(r"D:\lixingjun\maxtexh自动化")
NEW_BACKEND_SRC = Path(__file__).resolve().parents[1] / "src"


def _import_side(side: str, app_id: str):
    if side == "old":
        root = str(OLD_PROJECT_ROOT)
        if root not in sys.path:
            sys.path.insert(0, root)
        # 防止老仓目录里意外混入 maxtech_backend
        for mod in list(sys.modules):
            if mod == "maxtech_backend" or mod.startswith("maxtech_backend."):
                del sys.modules[mod]
        import importlib

        from web.execution import RunContext as Ctx
        from web.inputs import resolve_inputs as resolver

        module = importlib.import_module(f"web.apps.{app_id}")
        return module.APP, Ctx, resolver, OLD_PROJECT_ROOT

    src = str(NEW_BACKEND_SRC)
    if src not in sys.path:
        sys.path.insert(0, src)
    from maxtech_backend.execution import RunContext as Ctx
    from maxtech_backend.inputs import resolve_inputs as resolver
    from maxtech_backend.registry import get_app

    return get_app(app_id), Ctx, resolver, NEW_BACKEND_SRC.parent


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--side", choices=("old", "new"), required=True)
    parser.add_argument(
        "--app", required=True, help="实际传给该侧 resolve_inputs / AppSpec 的应用 ID(老侧可能不同)"
    )
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--meta", required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()

    # 对拍固定用 spawn, 避免继承当前进程 sys.path 污染
    mp.set_start_method("spawn", force=True)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    workspace = Path(args.workspace)
    # 隔离工作目录配置: 避免读到老仓/新仓 state 里的工作目录覆盖我们的输入
    raw_inputs = json.loads(Path(args.input_root, "raw_inputs.json").read_text(encoding="utf-8"))
    meta: dict = {"side": args.side, "case": args.case, "app": args.app}
    try:
        app, Ctx, resolver, _ = _import_side(args.side, args.app)
        resolved, origin, _ = resolver(app, raw_inputs, workspace_root=workspace)
        ctx = Ctx(
            run_id=f"parity-{args.side}-{args.case}",
            app=app,
            output_dir=out_dir,
            inputs=resolved,
            inputs_origin=origin,
            options={},
            emit=lambda _event: None,
        )
        app.run(ctx)
        meta["status"] = "succeeded"
        meta["resolved_inputs"] = {k: str(v) for k, v in resolved.items()}
        meta["warnings"] = [str(w) for w in getattr(ctx, "_warnings", [])]
        meta["summary"] = {str(k): str(v) for k, v in getattr(ctx, "_summary", {}).items()}
    except Exception as exc:  # noqa: BLE001
        meta["status"] = "failed"
        meta["error"] = f"{type(exc).__name__}: {exc}"
        meta["traceback"] = traceback.format_exc(limit=12)
    Path(args.meta).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if meta["status"] == "succeeded" else 1


if __name__ == "__main__":
    raise SystemExit(main())
