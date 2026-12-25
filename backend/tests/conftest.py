"""测试公共配置: 最小 AppSpec 替身(老测试只用到 ``app.id`` 与 ``app.stages``)。"""

from __future__ import annotations

from maxtech_backend.specs import AppSpec, StageSpec


def stub_app(app_id: str, stage_ids: tuple[str, ...]) -> AppSpec:
    """最小 AppSpec: ``RunContext`` 只用 ``app.id`` 与 ``app.stages``(阶段顺序校验)。

    老项目里这几个测试直接取 ``web/apps/<id>.py`` 的完整声明; W1 只声明了 2 个示例应用,
    所以按同样的阶段序列在测试里构造最小声明, 不改任何断言。
    """
    weight = 100 // len(stage_ids)
    stages = tuple(StageSpec(stage_id, stage_id, weight) for stage_id in stage_ids)
    return AppSpec(
        id=app_id,
        name=app_id,
        tagline="",
        description="",
        icon="",
        order=0,
        slots=(),
        outputs=(),
        stages=stages,
        input_example={},
        output_example={},
        run=lambda ctx: None,
    )
