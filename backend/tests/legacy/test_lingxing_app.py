"""领星应用层: 「下载」按钮的判据(只有只建任务且拿到清单才出现)。"""

from __future__ import annotations

from web.apps.lingxing_download import APP, _download_inputs

from lingxing_download import web_task


def _run(mode: str, *, status: str = "succeeded", artifacts: list[dict] | None = None) -> dict:
    return {
        "status": status,
        "inputs": {
            "jobs": f"{web_task.JOB_SALES_WEEK},{web_task.JOB_OPS_TABLE}",
            "sites": "US,JP",
            "mode": mode,
        },
        "artifacts": artifacts
        if artifacts is not None
        else [
            {
                "kind": "dump",
                "filename": "tasks_20261207_092400.json",
                "path": r"D:\x\outputs\领星导出 2026-12-07 0924\tasks_20261207_092400.json",
            }
        ],
    }


def test_submit_run_offers_download_and_reuses_manifest():
    inputs = _download_inputs(_run(web_task.MODE_SUBMIT))

    assert inputs is not None
    assert inputs["mode"] == web_task.MODE_DOWNLOAD
    assert inputs["manifest"].endswith("tasks_20261207_092400.json")
    assert inputs["jobs"] == f"{web_task.JOB_SALES_WEEK},{web_task.JOB_OPS_TABLE}"
    assert inputs["sites"] == "US,JP"


def test_full_run_has_no_download_button():
    assert _download_inputs(_run(web_task.MODE_FULL)) is None


def test_download_run_has_no_download_button():
    assert _download_inputs(_run(web_task.MODE_DOWNLOAD)) is None


def test_failed_run_has_no_download_button():
    assert _download_inputs(_run(web_task.MODE_SUBMIT, status="failed")) is None


def test_run_without_manifest_has_no_download_button():
    assert _download_inputs(_run(web_task.MODE_SUBMIT, artifacts=[])) is None


def test_app_declares_download_action_and_has_no_primary_slot():
    assert [action.id for action in APP.run_actions] == ["download"]
    assert APP.primary_slot == ""
    assert APP.preview is not None
    payload = APP.to_dict()
    assert payload["template"] == "download"
    assert payload["run_actions"][0]["label"] == "下载"
    assert [slot["id"] for slot in payload["slots"]] == [
        "jobs",
        "sites",
        "sales_sites",
        "mode",
        "browser",
        "manifest",
    ]


def test_browser_defaults_to_backstage_and_download_keeps_choice():
    assert web_task._headless({}) is True
    assert web_task._headless({"browser": web_task.BROWSER_BACKSTAGE}) is True
    assert web_task._headless({"browser": web_task.BROWSER_VISIBLE}) is False

    inputs = _download_inputs(_run(web_task.MODE_SUBMIT))
    assert inputs is not None
    assert inputs["browser"] == web_task.BROWSER_BACKSTAGE
