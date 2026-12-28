"""UI 操作层统一出口: 页面层只从这里 import, 改定位只动 ui/ 里的模块。"""

from __future__ import annotations

from lingxing_download.ui.common import (
    CLICKABLE,
    DIALOG_SEL,
    SURFACE_SEL,
    XPATH,
    any_checked,
    by_xpath,
    click_text,
    clickable,
    describe,
    find_text,
    is_checked,
    safe_click,
    save_html,
    visible,
)
from lingxing_download.ui.country import (
    countries_summary,
    find_country_trigger,
    select_countries,
    selected_tags,
    verify_countries,
)
from lingxing_download.ui.date import date_inputs, read_value, set_date_range
from lingxing_download.ui.export_config import configure_export
from lingxing_download.ui.export_dialog import (
    ExportRejected,
    close_export_dialog,
    confirm_export,
    prepare_export_dialog,
    prepare_export_fields,
    wait_submit_notice,
)
from lingxing_download.ui.sales_stat_dialog import select_all_headers
from lingxing_download.ui.sales_stat_dialog import set_currency as set_sales_stat_currency
from lingxing_download.ui.sales_stat_dialog import (
    set_date_granularity as set_sales_stat_date_granularity,
)
from lingxing_download.ui.sales_stat_dialog import set_dimension as set_sales_stat_dimension
from lingxing_download.ui.sales_stat_dialog import set_display as set_sales_stat_display
from lingxing_download.ui.table import table_total, wait_total_settled
from lingxing_download.ui.toolbar import (
    button_dump,
    click_export,
    click_reset,
    click_select_by_value,
    click_tab,
    find_export_icon,
    open_export_dialog,
    pause_for_manual,
    set_choice,
    wait_export_ready,
)
from lingxing_download.ui.waits import (
    cascader_panel,
    dismiss_overlays,
    open_page,
    overlay_dump,
    visible_panel,
    wait_dialog,
    wait_export_surface,
    wait_idle,
    wait_table,
)

__all__ = [
    "ExportRejected",
    "CLICKABLE",
    "DIALOG_SEL",
    "SURFACE_SEL",
    "XPATH",
    "any_checked",
    "button_dump",
    "by_xpath",
    "cascader_panel",
    "click_export",
    "click_reset",
    "click_select_by_value",
    "click_tab",
    "click_text",
    "clickable",
    "close_export_dialog",
    "configure_export",
    "confirm_export",
    "countries_summary",
    "date_inputs",
    "describe",
    "dismiss_overlays",
    "find_country_trigger",
    "find_export_icon",
    "find_text",
    "is_checked",
    "open_export_dialog",
    "open_page",
    "overlay_dump",
    "pause_for_manual",
    "prepare_export_dialog",
    "prepare_export_fields",
    "read_value",
    "safe_click",
    "save_html",
    "select_all_headers",
    "select_countries",
    "selected_tags",
    "set_choice",
    "set_date_range",
    "set_sales_stat_currency",
    "set_sales_stat_date_granularity",
    "set_sales_stat_dimension",
    "set_sales_stat_display",
    "table_total",
    "verify_countries",
    "visible",
    "visible_panel",
    "wait_dialog",
    "wait_export_ready",
    "wait_export_surface",
    "wait_idle",
    "wait_submit_notice",
    "wait_table",
    "wait_total_settled",
]
