"""补下载: 还在生成的编号要等, 不能一秒判「未生成」。"""

from __future__ import annotations

from pathlib import Path

import pytest

from lingxing_download import export_center
from lingxing_download.config import Task


class _Row:
    def __init__(self, text: str) -> None:
        self.text = text

    def inner_text(self) -> str:
        return self.text


class _Page:
    """只模拟 download_from_manifest 用到的那几个动作。"""

    def __init__(self) -> None:
        self.rounds = 0
        self.waited_ms = 0

    def goto(self, *_args, **_kwargs) -> None:
        self.rounds += 1

    def wait_for_timeout(self, ms: int) -> None:
        self.waited_ms += ms


@pytest.fixture
def manifest(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    task = Task(name="asin_us_261110", page="performance_asin", countries=("US",))
    results = [
        {
            "任务": task.name,
            "编号": "2131",
            "报告名称": "产品表现ASIN",
            "状态": "已提交",
            "文件": "",
            "说明": "",
        }
    ]
    monkeypatch.setattr(
        export_center, "read_manifest", lambda _p: (results, {task.name: task}, None, None)
    )
    monkeypatch.setattr(export_center, "wait_idle", lambda *_a, **_k: None)
    monkeypatch.setattr(export_center, "_wait_rows", lambda *_a, **_k: True)
    monkeypatch.setattr(export_center, "_scan", lambda _p: ({}, [], 1))
    monkeypatch.setattr(export_center, "_write_manifest", lambda *_a, **_k: Path("out.json"))
    return task


def test_keeps_waiting_until_the_row_is_ready(
    manifest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    page = _Page()
    statuses = iter(["pending", "pending", "ready"])
    seen: list[str] = []

    def fake_locate(_page, _task_id):
        try:
            text = {"ready": "已完成 下载", "pending": "处理中..."}[next(statuses)]
        except StopIteration:
            text = "已完成 下载"
        return _Row(text)

    monkeypatch.setattr(export_center, "_locate_row", fake_locate)
    monkeypatch.setattr(
        export_center,
        "_save_download",
        lambda *a, **k: export_center._result(
            k["task"], k["task_id"], k["name"], "已下载", "f.xlsx"
        ),
    )

    results, _ = export_center.download_from_manifest(page, Path("m.json"), tmp_path, interval_s=1)

    assert results[0]["状态"] == "已下载"
    assert page.rounds == 3  # 前两轮只是等, 第三轮才下
    assert page.waited_ms == 2000  # 每轮之间真的歇了 1s, 不是空转


def test_gives_up_only_after_wait_s_and_says_how_long_it_waited(
    manifest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    page = _Page()
    monkeypatch.setattr(export_center, "_locate_row", lambda *_a: _Row("处理中..."))

    results, _ = export_center.download_from_manifest(
        page, Path("m.json"), tmp_path, wait_s=3, interval_s=1
    )

    assert results[0]["状态"] == "未生成"
    assert "已等" in results[0]["说明"] and "不用重建" in results[0]["说明"]
    assert page.waited_ms >= 2000


def test_failed_row_stops_immediately(manifest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    page = _Page()
    monkeypatch.setattr(
        export_center, "_locate_row", lambda *_a: _Row("生成失败 单次导出最多100万行")
    )

    results, _ = export_center.download_from_manifest(
        page, Path("m.json"), tmp_path, wait_s=600, interval_s=1
    )

    assert results[0]["状态"] == "失败"
    assert "100万行" in results[0]["说明"]
    assert page.waited_ms == 0  # 领星明确失败就不等了
