"""三合一文件定位口径: 只读输入目录, 不按修改时间猜。

与销量对比同一套规则: 目录里恰好一份才自动用, 多份必须指定, 指定了目录外的文件直接拒绝。
"""

from __future__ import annotations

import os
import time

import pytest

from maxtech_backend.tools.three_in_one import pipeline


def _touch(path, age_seconds: float = 0) -> None:
    path.write_bytes(b"")
    if age_seconds:
        stamp = time.time() - age_seconds
        os.utime(path, (stamp, stamp))


def test_single_file_in_dir_is_used(tmp_path) -> None:
    source = tmp_path / "三合一-2026-12.xlsx"
    _touch(source)

    assert pipeline.pick_source({"input_dir": str(tmp_path)}) == source


def test_two_files_require_explicit_choice(tmp_path) -> None:
    _touch(tmp_path / "三合一-2026-11.xlsx", age_seconds=3600)
    _touch(tmp_path / "三合一-2026-12.xlsx")

    with pytest.raises(ValueError) as error:
        pipeline.pick_source({"input_dir": str(tmp_path)})

    message = str(error.value)
    assert "2 份三合一文件" in message
    assert "三合一-2026-11.xlsx" in message
    assert "不按修改时间" in message


def test_explicit_file_inside_dir_is_used_even_if_older(tmp_path) -> None:
    old = tmp_path / "三合一-2026-11.xlsx"
    _touch(old, age_seconds=3600)
    _touch(tmp_path / "三合一-2026-12.xlsx")

    assert pipeline.pick_source({"input_dir": str(tmp_path), "source_file": old.name}) == old


def test_explicit_file_alone_is_used(tmp_path) -> None:
    source = tmp_path / "三合一-2026-12.xlsx"
    _touch(source)

    assert pipeline.pick_source({"source_file": str(source)}) == source


def test_explicit_file_outside_dir_is_rejected(tmp_path) -> None:
    data_dir = tmp_path / "三合一合并"
    data_dir.mkdir()
    outside = tmp_path / "三合一-2026-12.xlsx"
    _touch(outside)

    with pytest.raises(ValueError) as error:
        pipeline.pick_source({"input_dir": str(data_dir), "source_file": str(outside)})

    assert "只读输入目录" in str(error.value)


def test_no_file_is_reported(tmp_path) -> None:
    with pytest.raises(ValueError) as error:
        pipeline.pick_source({"input_dir": str(tmp_path)})

    assert "找不到匹配" in str(error.value)


def test_preflight_lists_all_competing_files(tmp_path) -> None:
    _touch(tmp_path / "三合一-2026-11.xlsx", age_seconds=3600)
    _touch(tmp_path / "三合一-2026-12.xlsx")

    report = pipeline.preflight({"input_dir": str(tmp_path)})

    assert report["ok"] is False
    check = report["checks"][0]
    assert check["level"] == "error"
    assert "2 份三合一文件" in check["message"]
    assert len(check["matched_files"]) == 2
