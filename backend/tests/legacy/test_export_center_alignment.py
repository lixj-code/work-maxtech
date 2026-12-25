"""导出中心「本批行 → 任务」配对: 认不齐时宁可不下, 也不许内容与文件名错位。"""

from __future__ import annotations

from lingxing_download.config import Task
from lingxing_download.export_center import TaskRow, _align_rows, record_submitted

LISTING_US = Task(name="listing_us", page="listing", countries=("US",))
LISTING_JP = Task(name="listing_jp", page="listing", countries=("JP",))
PERF_ASIN = Task(
    name="product_performance_asin_day",
    page="performance",
    dim="ASIN",
    currency="原币种",
    granularity="日",
    use_date_range=True,
)


def _row(task_id: str, name: str, status: str = "ready") -> TaskRow:
    return TaskRow(task_id=task_id, name=name, status=status, added=None, text=name)


def test_aligns_within_type_even_when_rows_are_reordered():
    tasks = [LISTING_US, PERF_ASIN]
    rows = [_row("102", "产品表现ASIN日20261203"), _row("101", "Listing20261203")]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert unmatched == []
    assert leftover == []
    assert pairs["listing_us"].task_id == "101"
    assert pairs["product_performance_asin_day"].task_id == "102"


def test_short_listing_group_is_left_alone_but_performance_still_pairs():
    tasks = [LISTING_US, LISTING_JP, PERF_ASIN]
    rows = [_row("101", "Listing20261203"), _row("102", "产品表现ASIN日20261203")]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert [task.name for task in unmatched] == ["listing_us", "listing_jp"]
    assert set(pairs) == {"product_performance_asin_day"}
    assert leftover == []


def test_extra_row_is_reported_instead_of_being_merged():
    tasks = [LISTING_US]
    rows = [_row("101", "Listing20261203"), _row("102", "Listing20261203")]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert pairs == {}
    assert [task.name for task in unmatched] == ["listing_us"]
    assert [row.task_id for row in leftover] == ["101", "102"]


def test_unknown_names_fall_back_to_submission_order():
    tasks = [LISTING_US, PERF_ASIN]
    rows = [_row("101", "导出20261203"), _row("102", "导出20261204")]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert unmatched == []
    assert leftover == []
    assert pairs["listing_us"].task_id == "101"
    assert pairs["product_performance_asin_day"].task_id == "102"


def test_unknown_names_with_count_mismatch_refuse_to_guess():
    tasks = [LISTING_US, PERF_ASIN]
    rows = [_row("101", "导出20261203")]

    pairs, unmatched, leftover = _align_rows(rows, tasks)

    assert pairs == {}
    assert len(unmatched) == 2
    assert len(leftover) == 1


def test_record_submitted_leaves_short_group_without_id(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "lingxing_download.export_center._write_manifest",
        lambda results, **kwargs: tmp_path / "tasks_test.json",
    )

    results, _ = record_submitted([LISTING_US, LISTING_JP], [_row("101", "Listing20261203")])

    assert [item["编号"] for item in results] == ["", ""]
    assert all(item["状态"] == "未生成" for item in results)
