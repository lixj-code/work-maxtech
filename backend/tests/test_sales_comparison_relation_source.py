"""关系表定位口径: 只读输入目录, 不按修改时间猜。

用户 2026-12-08 明确: 工具只读自己的输入目录; 目录里有多份关系表时必须让人选,
不能"谁最新读谁"。
"""

from __future__ import annotations

import os
import time

import pytest

from maxtech_backend.tools.sales_comparison import pipeline


def _touch(path, age_seconds: float = 0) -> None:
    path.write_bytes(b"")
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


def test_single_relation_in_dir_is_used(tmp_path) -> None:
    relation = tmp_path / "关系表-2026.12.07 - 终.xlsx"
    _touch(relation)

    assert pipeline.pick_relation(tmp_path) == relation


def test_two_relations_require_explicit_choice(tmp_path) -> None:
    _touch(tmp_path / "关系表-2026.11.30 - 终.xlsx", age_seconds=3600)
    newest = tmp_path / "关系表-2026.12.07 - 终.xlsx"
    _touch(newest)

    with pytest.raises(ValueError) as error:
        pipeline.pick_relation(tmp_path)

    message = str(error.value)
    assert "2 份关系表" in message
    assert "关系表-2026.11.30 - 终.xlsx" in message
    assert "关系表-2026.12.07 - 终.xlsx" in message
    assert "不按修改时间" in message


def test_explicit_relation_inside_dir_is_used_even_if_older(tmp_path) -> None:
    old = tmp_path / "关系表-2026.11.30 - 终.xlsx"
    _touch(old, age_seconds=3600)
    _touch(tmp_path / "关系表-2026.12.07 - 终.xlsx")

    assert pipeline.pick_relation(tmp_path, old.name) == old


def test_explicit_relation_outside_dir_is_rejected(tmp_path) -> None:
    data_dir = tmp_path / "销量对比"
    data_dir.mkdir()
    outside = tmp_path / "关系表-2026.12.07 - 终.xlsx"
    _touch(outside)

    with pytest.raises(ValueError) as error:
        pipeline.pick_relation(data_dir, str(outside))

    assert "只读输入目录" in str(error.value)


def test_explicit_relation_with_unsupported_suffix_is_rejected(tmp_path) -> None:
    outside = tmp_path / "关系表-2026.12.07.txt"
    outside.write_text("x", encoding="utf-8")

    with pytest.raises(ValueError) as error:
        pipeline.pick_relation(tmp_path, str(outside))

    assert "只支持" in str(error.value)


def test_no_relation_is_reported(tmp_path) -> None:
    with pytest.raises(ValueError) as error:
        pipeline.pick_relation(tmp_path)

    assert "找不到匹配" in str(error.value)


def test_legacy_product_file_is_not_treated_as_relation(tmp_path) -> None:
    legacy = tmp_path / "relation_table-2026.12.07.xlsx"
    _touch(legacy)

    with pytest.raises(ValueError):
        pipeline.pick_relation(tmp_path)


def test_preflight_flags_multiple_relations(tmp_path) -> None:
    _touch(tmp_path / "关系表-2026.11.30 - 终.xlsx", age_seconds=3600)
    _touch(tmp_path / "关系表-2026.12.07 - 终.xlsx")

    report = pipeline.preflight({"input_dir": str(tmp_path)})

    relation_check = next(
        check for check in report["checks"] if check["slot_id"] == "relation_file"
    )
    assert relation_check["level"] == "error"
    assert "2 份关系表" in relation_check["message"]
    assert len(relation_check["matched_files"]) == 2
