"""wait_submit_notice: 用「节点打标记」认新通知, 不能按文案忽略。

2026-12-11 英国站: 上一单的「导出文件准备完毕」还挂在页面上, 新一单提交通知文案一模一样,
旧实现把文案当集合忽略, 新通知被一起吞掉, 等满 40 秒判失败, 整条任务白重建一遍。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingxing_download.ui import export_dialog  # noqa: E402


class FakePage:
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)
        self.evaluate_calls: list[object] = []

    def evaluate(self, script: str, arg: object = None) -> object:
        self.evaluate_calls.append(arg)
        if "querySelectorAll" in script and "removeAttribute" not in script:  # 轮询
            if not self.texts:
                return []
            return [self.texts.pop(0)]
        if "removeAttribute" in script:  # 清理标记
            return True
        return 2  # 打标记数量

    def wait_for_timeout(self, _ms: int) -> None:
        return None


def test_同文案旧通知不再吞掉新通知() -> None:
    page = FakePage(["导出文件准备完毕"])
    # 旧实现传进来的 ignore 集合就算含同文案, 也不该影响判断
    ok = export_dialog.wait_submit_notice(page, timeout_s=5, ignore={"导出文件准备完毕"})
    assert ok is True


def test_超时返回空串并清理标记() -> None:
    page = FakePage([])
    assert export_dialog.wait_submit_notice(page, timeout_s=0.2) is False
    assert any(
        isinstance(arg, str) and arg == export_dialog._SEEN_ATTR for arg in page.evaluate_calls
    ), "结束时必须清掉标记, 避免节点复用时误判"


def test_无关通知噪音不算提交成功() -> None:
    page = FakePage(["提交成功, 请前往刊登队列"])
    assert export_dialog.wait_submit_notice(page, timeout_s=0.2) is False


def test_领星拒绝导出时立刻抛错不带重试() -> None:
    page = FakePage(["单次导出最多100万行，请增加筛选，分批导出"])
    try:
        export_dialog.wait_submit_notice(page, timeout_s=5)
    except export_dialog.ExportRejected as exc:
        assert "100万行" in str(exc)
    else:
        raise AssertionError("领星明确拒绝时应该抛 ExportRejected, 不该等满超时")


def test_正常提交通知不会被当成拒绝() -> None:
    page = FakePage(["导出文件准备完毕 点击 立即下载 ，或稍后在 导出中心 进行下载"])
    assert export_dialog.wait_submit_notice(page, timeout_s=5)
