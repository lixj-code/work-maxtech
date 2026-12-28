"""relation_table · 加载层: 定位源文件 → 并行读取归一 → 按分组合并。

各来源的结构差异都在 sources/ 下的模块里,这里只做编排。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from maxtech_backend.tools.relation_table.cleaning import clean
from maxtech_backend.tools.relation_table.constants import DATA_COLS, GROUP_ORDER
from maxtech_backend.tools.relation_table.sources import REGISTRY
from maxtech_backend.tools.relation_table.sources.common import Source, read, to_target
from maxtech_backend.utils import log
from maxtech_backend.utils.files import find_latest, glob_any

MAX_WORKERS = 6  # calamine 解析会释放 GIL,实测 4~6 线程约 1.9 倍


def locate(
    directory: Path,
    extra_dirs: tuple[Path, ...] = (),
    on_missing: Callable[[str], None] | None = None,
) -> list[tuple[Source, list[Path]]]:
    """按注册表定位源文件;缺失的来源提示后跳过(所有来源均可选)。

    查找顺序: ``directory`` 优先,``extra_dirs``(公用库)兜底;同名文件用项目内的。
    """
    found: list[tuple[Source, list[Path]]] = []
    for source in REGISTRY:
        files = _files(directory, source, extra_dirs)
        if files:
            found.append((source, files))
        else:
            message = (
                f"[{source.channel}] {source.name}: 未找到匹配 {source.patterns} 的文件,跳过该来源"
            )
            if on_missing is not None:
                on_missing(message)
            else:
                log.warn(message)
    return found


def load(
    found: list[tuple[Source, list[Path]]],
    workers: int = MAX_WORKERS,
    on_event: Callable[[dict], None] | None = None,
) -> dict[str, pd.DataFrame]:
    """并行加载各来源,按分组合并;返回 ``{分组: 明细}``,顺序即 GROUP_ORDER(sheet 顺序)。

    :param on_event: 每读完一个来源回调一次结构化数据(网页用它显示"各来源读取行数")
    :raises ValueError: 目录中没有任何可处理的来源文件时
    """
    if not found:
        raise ValueError("目录中没有任何可处理的来源文件")

    def _one(source: Source, paths: list[Path]) -> tuple[Source, pd.DataFrame, int, float]:
        started = time.perf_counter()
        frames: list[pd.DataFrame] = []
        raw = 0
        for path in paths:
            frame = to_target(read(source, path), source, path.name)
            raw += len(frame)
            # 读取后立即按数据列去重: 只在「来源」列不同(不同文件导出的同一行)不算差异,
            # 否则跨文件重复要一路带到分组去重,仓储费这类 120 万行的来源尤其吃亏
            frames.append(frame.drop_duplicates(subset=DATA_COLS))
        merged = pd.concat(frames, ignore_index=True)
        merged = merged.drop_duplicates(subset=DATA_COLS, keep="first")
        return source, merged, raw, time.perf_counter() - started

    with ThreadPoolExecutor(max_workers=min(workers, len(found))) as pool:
        results = list(pool.map(lambda item: _one(*item), found))

    groups: dict[str, list[pd.DataFrame]] = {}
    log.info("处理:")
    for source, frame, raw, elapsed in results:
        log.info(
            f"  [{source.channel}/{source.name}] 读取 {raw} 行 -> "
            f"来源内去重 {len(frame)} 行, {elapsed:.1f} 秒"
        )
        groups.setdefault(source.name, []).append(frame)
        if on_event is not None:
            on_event(
                {
                    "phase": "source",
                    "channel": source.channel,
                    "name": source.name,
                    "raw_rows": raw,
                    "kept_rows": len(frame),
                    "elapsed_sec": round(elapsed, 1),
                }
            )

    # 分组内: 统一清洗 → 按数据列去重(注册表顺序保留首条,来源随首条);一个分组一张 sheet,不跨分组
    log.info("分组清洗+去重:")
    merged_groups: dict[str, pd.DataFrame] = {}
    for name, frames in groups.items():
        merged = clean(pd.concat(frames, ignore_index=True))
        before = len(merged)
        merged = merged.drop_duplicates(subset=DATA_COLS, keep="first")
        log.info(f"  [{name}] {before} -> {len(merged)} 行(去重 {before - len(merged)})")
        merged_groups[name] = merged

    # sheet 顺序跟 GROUP_ORDER 走;注册表里新增但没登记顺序的分组排到最后,避免静默丢数据
    order = {name: index for index, name in enumerate(GROUP_ORDER)}
    return dict(sorted(merged_groups.items(), key=lambda item: order.get(item[0], len(order))))


def _files(directory: Path, source: Source, extra_dirs: tuple[Path, ...] = ()) -> list[Path]:
    """一个来源对应的文件: latest 只取最新一个,否则取全部匹配(去重排序)。

    多目录时按顺序查找,同名文件先出现的胜出 -> 项目内的文件优先于公用库。
    """
    folders = [directory, *extra_dirs]
    if source.latest:
        for folder in folders:
            try:
                return [find_latest(folder, source.patterns[0])]
            except FileNotFoundError:
                continue
        return []

    result: dict[str, Path] = {}
    for folder in folders:
        for path in glob_any(folder, source.patterns):
            result.setdefault(path.name, path)
    return sorted(result.values(), key=lambda item: item.name)
