"""泳道隔离: WB_OUTPUTS_DIR 让每个 AI 的产物落在各自目录(多 AI 并行不串)。

规则见 docs/AI协作/多AI并行-协作守则.md, 入口脚本 scripts/lane.ps1。
"""

from __future__ import annotations

from pathlib import Path

from maxtech_backend import config


def test_outputs_dir_follows_default(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv(config.OUTPUTS_ENV, raising=False)
    assert config.workspace_outputs_dir(tmp_path) == tmp_path / "outputs"


def test_outputs_dir_override(monkeypatch, tmp_path: Path) -> None:
    lane = tmp_path / "lane-outputs"
    monkeypatch.setenv(config.OUTPUTS_ENV, str(lane))
    assert config.workspace_outputs_dir(tmp_path) == lane
    # 产物目录整体搬到覆盖路径, 不再挂在 x\\outputs 下
    assert config.workspace_output_dir(tmp_path, "关系表").parent == lane


def test_outputs_dir_override_tolerates_quotes(monkeypatch, tmp_path: Path) -> None:
    lane = tmp_path / "lane-outputs"
    monkeypatch.setenv(config.OUTPUTS_ENV, f'"{lane}"')
    assert config.workspace_outputs_dir(tmp_path) == lane


def test_blank_override_ignored(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv(config.OUTPUTS_ENV, "   ")
    assert config.workspace_outputs_dir(tmp_path) == tmp_path / "outputs"

