"""分段计时: 每个步骤/阶段的耗时打进运行日志, 优化速度前先看真实分布。

用法:
    with timing.timed("选国家"):
        select_countries(...)

runner 启动时用 set_logger(log) 把日志接过去, 会计时也写进 logs/batch_*.log;
没接的话默认 print。跑到最后打印 summary(), 同名步骤自动累加。

计时本身开销只有 perf_counter 两次调用, 不需要开关。
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

_log: Callable[[str], None] = print
_records: dict[str, list[float]] = {}


def set_logger(fn: Callable[[str], None]) -> None:
    """把日志出口换成 runner.log, 计时行就能进运行日志文件。"""
    global _log
    _log = fn


def _fmt(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f}ms"
    if seconds < 60:
        return f"{seconds:.1f}s"
    return f"{seconds // 60:.0f}m{seconds % 60:.0f}s"


@contextmanager
def timed(label: str) -> Iterator[None]:
    """给一个步骤计时; 异常退出也记一条(便于看失败前卡在哪)。"""
    start = time.perf_counter()
    try:
        yield
    finally:
        cost = time.perf_counter() - start
        _records.setdefault(label, []).append(cost)
        _log(f"[耗时] {label}: {_fmt(cost)}")


def elapsed(start: float) -> str:
    """从 start(time.perf_counter() 的值) 到现在的墙钟耗时。"""
    return _fmt(time.perf_counter() - start)


def summary() -> str:
    """按步骤汇总: 同名累加并标次数, 按总耗时降序 —— 先看最贵的。"""
    if not _records:
        return ""
    rows = sorted(
        ((label, sum(values), len(values)) for label, values in _records.items()),
        key=lambda row: row[1],
        reverse=True,
    )
    lines = ["===== 耗时汇总 ====="]
    for label, cost, count in rows:
        times = f" x{count}" if count > 1 else ""
        lines.append(f"{label}{times}: {_fmt(cost)}")
    return "\n".join(lines)
