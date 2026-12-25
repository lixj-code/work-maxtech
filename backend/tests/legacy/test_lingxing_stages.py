"""领星两段式运行的阶段条: 跳过的阶段要显示「跳过」, 顺序不能乱。"""

from __future__ import annotations

from lingxing_download.web_task import STAGE_ORDER, _Stages


class _Handle:
    def __init__(self, sid: str, ctx: "_Ctx") -> None:
        self.sid = sid
        self.ctx = ctx
        self.terminal = False

    def detail(self, text: str) -> None:
        self.ctx.events.append((self.sid, "detail", text))

    def done(self, detail: str | None = None) -> None:
        self.terminal = True
        self.ctx.events.append((self.sid, "done", detail))

    def skip(self, reason: str) -> None:
        self.terminal = True
        self.ctx.events.append((self.sid, "skip", reason))


class _Ctx:
    def __init__(self) -> None:
        self.events: list[tuple] = []
        self.current: _Handle | None = None

    def stage(self, sid: str) -> _Handle:
        if self.current is not None and not self.current.terminal:
            self.current.done()
        self.events.append((sid, "enter", None))
        self.current = _Handle(sid, self)
        return self

    # 让 ctx.stage() 的返回值同时具备 Handle 行为, 简化 fake
    def __getattr__(self, name):
        return getattr(self.current, name)


def test_submit_mode_skips_generate_and_download_after_submit():
    ctx = _Ctx()
    stages = _Stages(ctx)
    for sid in ("launch", "snapshot", "submit"):
        stages(sid, f"{sid} 明细")
    stages.finish("编号到手")
    stages.skip_remaining("只建任务")

    kinds = [(sid, kind) for sid, kind, _ in ctx.events if kind != "enter"]
    assert ("submit", "done") in kinds
    assert ("generate", "skip") in kinds
    assert ("download", "skip") in kinds


def test_download_mode_jumps_straight_to_download():
    ctx = _Ctx()
    stages = _Stages(ctx)
    stages.goto("launch", "启动 Chrome")
    handle = stages.goto("download", "下载 3 个文件", reason="按清单下载")
    handle.detail("已下载 3 个")

    kinds = [(sid, kind) for sid, kind, _ in ctx.events if kind != "enter"]
    assert ("snapshot", "skip") in kinds
    assert ("submit", "skip") in kinds
    assert ("generate", "skip") in kinds
    assert ("download", "detail") in kinds
    assert "download" == stages._handle.sid


def test_stage_order_is_the_declared_one():
    assert STAGE_ORDER == ("launch", "snapshot", "submit", "generate", "download")
