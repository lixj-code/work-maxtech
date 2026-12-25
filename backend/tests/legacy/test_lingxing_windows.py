"""领星「下载什么」展开: 窗口必须和销量对比 / 运营表的口径逐日对齐。"""

from __future__ import annotations

import datetime as dt

import pytest

from lingxing_download import web_task

TODAY = dt.date(2026, 12, 4)
SITES = web_task.ASIN_SITES


def _length(start: dt.date, end: dt.date) -> int:
    return (end - start).days + 1


def _tasks(job: str) -> list:
    return [item.task for item in web_task._plan(job, SITES, TODAY)]


def test_weekly_windows_are_seven_days_ending_t_minus_2():
    spans = web_task._spans(TODAY, days=7, count=4)

    assert spans == [
        (dt.date(2026, 11, 26), dt.date(2026, 12, 2)),  # 当前
        (dt.date(2026, 11, 19), dt.date(2026, 11, 25)),  # 环比
        (dt.date(2025, 11, 26), dt.date(2025, 12, 2)),  # 去年同期
        (dt.date(2025, 11, 19), dt.date(2025, 11, 25)),  # 去年同期的环比
    ]


def test_30d_single_window_matches_the_sheet():
    assert web_task._spans(TODAY, days=30, count=1) == [
        (dt.date(2026, 11, 3), dt.date(2026, 12, 2))
    ]


def test_month_windows_are_complete_months_ending_last_month():
    spans = web_task._month_spans(TODAY)

    assert [start for start, _ in spans] == [
        dt.date(2026, 11, 1),  # 上月
        dt.date(2026, 10, 1),  # 上上月
        dt.date(2025, 11, 1),  # 去年同月
        dt.date(2025, 10, 1),  # 去年同月的前一月
    ]
    assert [end for _, end in spans] == [
        dt.date(2026, 11, 30),
        dt.date(2026, 10, 31),
        dt.date(2025, 11, 30),
        dt.date(2025, 10, 31),
    ]


def test_month_windows_handle_leap_february():
    spans = web_task._month_spans(dt.date(2028, 3, 15))

    assert spans[0] == (dt.date(2028, 2, 1), dt.date(2028, 2, 29))
    assert spans[2] == (dt.date(2027, 2, 1), dt.date(2027, 2, 28))


def test_sales_week_job_is_four_month_granularity_files():
    items = web_task._plan(web_task.JOB_SALES_WEEK, SITES, TODAY)

    assert len(items) == 4
    assert [item.label for item in items] == list(web_task.WEEK_LABELS)
    assert {item.task.granularity for item in items} == {"月"}
    assert {item.task.currency for item in items} == {"CNY"}
    assert [item.task.start for item in items] == [
        dt.date(2026, 11, 26),
        dt.date(2026, 11, 19),
        dt.date(2025, 11, 26),
        dt.date(2025, 11, 19),
    ]
    assert len({item.task.name for item in items}) == 4
    assert items[0].task.file_stem() == "产品表现 MSKU 月 2026.11.26-2026.12.02 全站"


def test_sales_month_job_is_four_full_months():
    items = web_task._plan(web_task.JOB_SALES_MONTH, SITES, TODAY)

    assert len(items) == 4
    assert [item.label for item in items] == list(web_task.MONTH_LABELS)
    assert [item.task.start for item in items] == [
        dt.date(2026, 11, 1),
        dt.date(2026, 10, 1),
        dt.date(2025, 11, 1),
        dt.date(2025, 10, 1),
    ]
    assert items[0].task.file_stem() == "产品表现 MSKU 月 2026.11.01-2026.11.30 全站"
    assert all(_length(item.task.start, item.task.end) >= 28 for item in items)


def test_ops_table_job_is_one_task_per_site_in_original_currency():
    items = web_task._plan(web_task.JOB_OPS_TABLE, ("US", "JP", "MX", "AE", "SA"), TODAY)
    asin = [item for item in items if item.task.page == "performance"]

    assert len(items) == 10  # 5 个站点 × (产品表现 ASIN + Listing)
    assert [item.job for item in items] == [web_task.JOB_OPS_TABLE] * 10
    assert [item.label for item in asin] == ["US ASIN", "JP ASIN", "MX ASIN", "AE ASIN", "SA ASIN"]
    assert [item.task.countries for item in asin] == [
        ("US",),
        ("JP",),
        ("MX",),
        ("AE",),
        ("SA",),
    ]
    assert {item.task.granularity for item in asin} == {"日"}
    assert {item.task.currency for item in asin} == {"原币种"}
    assert len({item.task.name for item in items}) == 10
    assert asin[0].task.file_stem() == "产品表现 ASIN 日 2026.11.03-2026.12.02 US"


def test_ops_table_adds_one_listing_per_selected_site():
    items = web_task._plan(web_task.JOB_OPS_TABLE, ("US", "JP"), TODAY)
    listing = [item for item in items if item.task.page == "listing"]

    assert len(listing) == 2
    assert [item.label for item in listing] == ["US Listing", "JP Listing"]
    assert [item.task.countries for item in listing] == [("US",), ("JP",)]
    assert [item.task.name for item in listing] == ["listing_us", "listing_jp"]
    # Listing 是当前快照, 不按日期筛, 文件名不带日期段
    assert listing[0].task.file_stem() == "Listing US"
    assert (listing[0].task.start, listing[0].task.end) == (None, None)
    # 同一站点先出产品表现 ASIN, 紧跟它自己的 Listing
    assert [item.task.page for item in items] == [
        "performance",
        "listing",
        "performance",
        "listing",
    ]


def test_relation_job_carries_listing_performance_and_all_sites_sales_stat():
    items = web_task._plan(web_task.JOB_RELATION, ("US",), TODAY)

    assert len(items) == 3
    assert [item.label for item in items] == ["Listing", "产品表现 MSKU", "销量统计"]
    assert {item.job for item in items} == {web_task.JOB_RELATION}

    listing, perf, stat = (item.task for item in items)
    assert listing.page == "listing" and listing.file_stem() == "Listing 全站"

    # 关系表应用只认「产品表现MSKU*」: MSKU / 总 / CNY / 全站, 和销量统计同一个 14 天窗口
    assert perf.page == "performance" and perf.dim == "MSKU"
    assert (perf.granularity, perf.currency) == ("总", "CNY")
    assert perf.countries == web_task.ALL
    assert (perf.start, perf.end) == (dt.date(2026, 11, 19), dt.date(2026, 12, 2))
    assert _length(perf.start, perf.end) == 14
    assert perf.file_stem() == "产品表现 MSKU 总 2026.11.19-2026.12.02 全站"

    assert stat.page == "sales_stat"
    assert stat.countries == web_task.ALL
    assert (stat.dim, stat.display) == ("MSKU", "分列显示")
    assert (stat.granularity, stat.currency) == ("按天", "CNY")
    # 按天, 往前 14 天(含头尾), 结束日 T-2
    assert (stat.start, stat.end) == (dt.date(2026, 11, 19), dt.date(2026, 12, 2))
    assert _length(stat.start, stat.end) == 14
    assert stat.file_stem() == "销量统计-MSKU-分列显示 按天 2026.11.19-2026.12.02 全站"


def test_ops_table_job_follows_the_picked_sites_only():
    items = web_task._plan(web_task.JOB_OPS_TABLE, ("SA", "US"), TODAY)

    # 每个站点各一份 ASIN + 一份同站点的 Listing
    assert [item.task.countries for item in items] == [("SA",), ("SA",), ("US",), ("US",)]


def test_sales_stat_job_is_one_task_per_site_on_a_five_day_window():
    items = web_task._plan(
        web_task.JOB_SALES_STAT, SITES, TODAY, ("US", "DE", "AU")
    )

    assert len(items) == 3
    assert [item.label for item in items] == ["US", "DE", "AU"]
    assert [item.task.countries for item in items] == [("US",), ("DE",), ("AU",)]
    assert {item.task.page for item in items} == {"sales_stat"}
    assert {item.task.dim for item in items} == {"MSKU"}
    assert {item.task.display for item in items} == {"分列显示"}
    assert {item.task.metric for item in items} == {"销量"}
    assert {item.task.granularity for item in items} == {"按天"}
    assert {item.task.currency for item in items} == {"CNY"}
    # 结束日 T-2, 含头尾 5 天
    assert [item.task.start for item in items] == [dt.date(2026, 11, 28)] * 3
    assert [item.task.end for item in items] == [dt.date(2026, 12, 2)] * 3
    assert len({item.task.name for item in items}) == 3
    assert (
        items[0].task.file_stem()
        == "销量统计-MSKU-分列显示 按天 2026.11.28-2026.12.02 US"
    )


def test_sales_stat_file_stem_keeps_the_relation_table_prefix():
    from lingxing_download.config import TASKS

    stem = TASKS["sales_stat_msku"].file_stem(dt.date(2026, 12, 1), dt.date(2026, 12, 5))

    assert stem.startswith("销量统计-MSKU-分列显示")
    assert stem.endswith("2026.12.01-2026.12.05 全站")


def test_sales_sites_default_to_us_de_au_and_validate():
    assert web_task._sales_sites("") == ("US", "DE", "AU")
    assert web_task._sales_sites("us, de") == ("US", "DE")
    assert web_task._sales_sites("US,US,AU") == ("US", "AU")
    with pytest.raises(KeyError):
        web_task._sales_sites("US,XX")


def test_multi_select_keeps_job_order_and_labels():
    jobs = (web_task.JOB_SALES_WEEK, web_task.JOB_OPS_TABLE)
    items = web_task._plan_all(jobs, ("US", "JP"), TODAY)

    assert [item.job for item in items] == [web_task.JOB_SALES_WEEK] * 4 + [
        web_task.JOB_OPS_TABLE
    ] * 4
    assert len(items) == 8


def test_relation_job_dedupes_listing_when_combined():
    jobs = (web_task.JOB_RELATION, web_task.JOB_RELATION)
    items = web_task._plan_all(jobs, ("US",), TODAY)

    assert len(items) == 3
    assert len({item.task.name for item in items}) == 3


def test_preview_lists_every_group_with_file_names():
    preview = web_task.plan_preview({"jobs": "销量对比-周,运营表", "sites": "US,JP"})

    groups = {group["id"]: group for group in preview["groups"]}
    assert list(groups) == list(web_task.JOBS)
    assert set(groups) == {"销量对比-周", "销量对比-月", "运营表", "关系表", "销量统计"}
    assert groups["销量对比-周"]["count"] == 4
    assert groups["运营表"]["count"] == 4  # US/JP 各一份 ASIN + 各一份 Listing
    assert groups["关系表"]["count"] == 3
    assert groups["销量统计"]["count"] == 3
    assert groups["销量对比-周"]["files"][0]["file"].startswith("产品表现 MSKU 月 ")
    assert groups["运营表"]["files"][0]["file"].endswith("US.xlsx")
    assert [file["label"] for file in groups["运营表"]["files"]] == [
        "US ASIN",
        "US Listing",
        "JP ASIN",
        "JP Listing",
    ]
    assert [file["file"] for file in groups["运营表"]["files"][1::2]] == [
        "Listing US.xlsx",
        "Listing JP.xlsx",
    ]
    assert groups["关系表"]["files"][0]["file"] == "Listing 全站.xlsx"
    assert groups["关系表"]["files"][-1]["file"].startswith("销量统计-MSKU-分列显示 按天 ")
    assert groups["销量统计"]["files"][0]["file"].startswith("销量统计-MSKU-分列显示 按天 ")
    assert preview["total"] == 8


def test_preview_can_include_sales_stat_with_its_own_sites():
    preview = web_task.plan_preview(
        {"jobs": "销量统计", "sales_sites": "US,DE,AU", "sites": "US"}
    )

    assert preview["total"] == 3
    assert preview["sales_sites"] == ["US", "DE", "AU"]
    files = {group["id"]: group for group in preview["groups"]}["销量统计"]["files"]
    assert [item["label"] for item in files] == ["US", "DE", "AU"]


def test_jobs_are_deduped_and_ordered_by_declaration():
    assert web_task._jobs("运营表,销量对比-周,运营表") == (
        web_task.JOB_SALES_WEEK,
        web_task.JOB_OPS_TABLE,
    )
    assert web_task._jobs("") == (web_task.JOB_SALES_WEEK,)


def test_sites_default_to_all_five_when_empty():
    assert web_task._sites("") == SITES
    assert web_task._sites("us, jp") == ("US", "JP")
    assert web_task._sites("US,US,JP") == ("US", "JP")


def test_unknown_site_is_rejected_instead_of_silently_dropped():
    with pytest.raises(ValueError, match="不认识的站点"):
        web_task._sites("US,DE")


def test_unknown_job_is_rejected():
    with pytest.raises(ValueError, match="不认识的下载内容"):
        web_task._jobs("随便写的")
