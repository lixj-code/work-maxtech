"""最小安全修复的回归测试: 上传 ID 校验与 Host 白名单。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from maxtech_backend import config as config_mod
from maxtech_backend import inputs as inputs_mod
from maxtech_backend import staging
from maxtech_backend.main import app

client = TestClient(app)


@pytest.fixture
def uploads_root(tmp_path: Path, monkeypatch) -> Path:
    """把 UPLOADS_DIR 指到临时目录, 使 ../xxx、../../secret 都落在 tmp_path 内。"""
    uploads = tmp_path / "state" / "uploads"
    uploads.mkdir(parents=True)
    monkeypatch.setattr(config_mod, "UPLOADS_DIR", uploads)
    return uploads


@pytest.mark.parametrize("bad_ref", ["upload:../xxx", "upload:../../secret", "upload:../u_123"])
def test_relocate_uploads_ignores_traversal_refs(
    uploads_root: Path, tmp_path: Path, bad_ref: str
) -> None:
    """非法 upload_id 不得被搬移/删除, 也不得出现在 staging 元数据里。"""
    decoys = [
        tmp_path / "state" / "xxx",
        tmp_path / "secret",
    ]
    for decoy in decoys:
        decoy.mkdir(parents=True, exist_ok=True)
        (decoy / "keep.txt").write_text("secret", encoding="utf-8")
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    resolved, info = staging.relocate_uploads({"slot": bad_ref}, {"slot": bad_ref}, output_dir)

    assert resolved == {"slot": bad_ref}
    assert info is None
    for decoy in decoys:
        assert (decoy / "keep.txt").read_text(encoding="utf-8") == "secret"
    assert not (output_dir / "input").exists()


def test_relocate_uploads_accepts_valid_upload_id(uploads_root: Path, tmp_path: Path) -> None:
    """合法 upload:u_<12hex> 行为不变: 搬到 <output_dir>/input 并记录 staging。"""
    upload_id = inputs_mod.new_upload_id()
    assert inputs_mod.UPLOAD_ID_RE.match(upload_id)
    upload = uploads_root / upload_id
    upload.mkdir()
    (upload / "data.txt").write_text("uploaded", encoding="utf-8")
    decoy = tmp_path / "secret"
    decoy.mkdir()
    (decoy / "keep.txt").write_text("secret", encoding="utf-8")
    output_dir = tmp_path / "output"
    output_dir.mkdir()
    ref = f"{inputs_mod.UPLOAD_PREFIX}{upload_id}"

    resolved, info = staging.relocate_uploads({"slot": ref}, {"slot": str(upload)}, output_dir)

    assert resolved == {"slot": str(output_dir / "input")}
    assert info is not None
    assert info["upload_id"] == upload_id
    assert info["upload_ids"] == [upload_id]
    assert (output_dir / "input" / "data.txt").read_text(encoding="utf-8") == "uploaded"
    assert not upload.exists()
    assert (decoy / "keep.txt").read_text(encoding="utf-8") == "secret"


@pytest.mark.parametrize(
    "host", ["evil.example", "127.0.0.1.evil.com", "attacker:8000", "localhost:5173.evil.com"]
)
def test_invalid_host_rejected(host: str) -> None:
    """非本机 Host 直接拒绝, 不进入业务路由。"""
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "E_BAD_CLIENT"


@pytest.mark.parametrize(
    "host", ["127.0.0.1:8000", "localhost:5173", "[::1]:8000", "testserver"]
)
def test_allowed_local_host_passes(host: str) -> None:
    """本机 Host(含可选端口)与 pytest 默认 testserver 正常放行。"""
    response = client.get("/health", headers={"Host": host})
    assert response.status_code == 200
