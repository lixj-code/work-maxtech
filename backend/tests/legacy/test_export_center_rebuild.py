"""补建/配对: 少一条行时只丢那一条, 不把整组(其余 4 条)一起丢掉。"""

from __future__ import annotations

import datetime as dt

from lingxing_download.config import Task
from lingxing_download.export_center import (
    TaskRow,
    _align_rows,
    _merge_results,
    record_submitted,
)

BASE = dt.datetime(2026, 12, 11, 9, 15, 25)


def _listing(site: str) -> Task:
    return Task(name=f"listing_{site.lower()}", page="listing", countries=(site,))


def _row(task_id: str, name: str, added: dt.datetime, status: str = "ready") -> TaskRow:
    return TaskRow(task_id=task_id, name=name, status=status, added=added, text=name)


def _secs(value: float) -> dt.timedelta:
    return dt.timedelta(seconds=value)


# 5 条 Listing 提交时刻(和 2026-12-11 那批一样, 中间那条导出没落库)
SUBMIT_AT = {
    "listing_us": BASE,
    "listing_jp": BASE + _secs(40),
    "listing_mx": BASE + _secs(88),
    "listing_ae": BASE + _secs(135),
    "listing_sa": BASE + _secs(185),
}


def test_short_listing_group_pairs_by_submit_time_and_leaves_only_the_missing_one():
    tasks = [_listing(site) for site in ("US", "JP", "MX", "AE", "SA")]
    # 导出中心只有 4 行, 少了 AE 那条(提交比前后都晚, 但没有任何行落在它附近)
    rows = [
        _row("101", "Listing20261211", BASE + _secs(1)),
        _row("102", "Listing20261211", BASE + _secs(41)),
        _row("103", "Listing20261211", BASE + _secs(89)),
        _row("104", "Listing20261211", BASE + _secs(186)),
    ]

    pairs, unmatched, leftover = _align_rows(rows, tasks, SUBMIT_AT)

    assert [task.name for task in unmatched] == ["listing_ae"]
    assert leftover == []
    assert pairs["listing_us"].task_id == "101"
    assert pairs["listing_sa"].task_id == "104"


def test_time_pairing_never_assigns_one_row_to_two_tasks():
    tasks = [_listing("US"), _listing("JP")]
    rows = [_row("101", "Listing20261211", BASE + _secs(1))]
    submit_at = {"listing_us": BASE, "listing_jp": BASE + _secs(2)}

    pairs, unmatched, leftover = _align_rows(rows, tasks, submit_at)

    assert len(pairs) == 1
    assert len(unmatched) == 1
    assert leftover == []


def test_without_submit_time_short_group_is_still_left_alone():
    tasks = [_listing("US"), _listing("JP")]
    rows = [_row("101", "Listing20261211", BASE)]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert pairs == {}
    assert len(unmatched) == 2
    assert leftover == []


def test_record_submitted_marks_only_the_row_that_never_landed(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "lingxing_download.export_center._write_manifest",
        lambda results, **kwargs: tmp_path / "tasks_test.json",
    )
    tasks = [_listing("US"), _listing("JP")]
    rows = [_row("101", "Listing20261211", BASE + _secs(1))]

    results, _ = record_submitted(tasks, rows, submitted_at=SUBMIT_AT)

    assert results[0]["编号"] == "101"
    assert results[1]["编号"] == ""
    assert "没落库" in results[1]["说明"]


def test_merge_replaces_blank_entry_with_rebuilt_id():
    old = [
        {
            "任务": "listing_ae",
            "编号": "",
            "报告名称": "",
            "状态": "未生成",
            "文件": "",
            "说明": "没编号",
        },
        {
            "任务": "listing_us",
            "编号": "101",
            "报告名称": "Listing20261211",
            "状态": "已下载",
            "文件": "a.xlsx",
            "说明": "",
        },
    ]
    fresh = [
        {
            "任务": "listing_ae",
            "编号": "105",
            "报告名称": "Listing20261211",
            "状态": "已下载",
            "文件": "b.xlsx",
            "说明": "",
        },
    ]

    merged = _merge_results(old, fresh)

    assert [item["任务"] for item in merged] == ["listing_ae", "listing_us"]
    assert merged[0]["编号"] == "105"
    assert merged[1]["文件"] == "a.xlsx"
