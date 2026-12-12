from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("SETTOSOCIAL_DATA_DIR", str(tmp_path))
    # No ffmpeg, so the background worker leaves clips alone. test_worker.py runs the
    # worker itself.
    monkeypatch.setenv("SETTOSOCIAL_FFMPEG", str(tmp_path / "no-ffmpeg.exe"))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def staff(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """A client signed in to the admin dashboard."""
    monkeypatch.setattr(app.state, "admin_key", "secret")
    res = client.post("/api/admin/login", json={"key": app.state.admin_key})
    assert res.status_code == 200
    # The dashboard only offers a video when the server has ffmpeg.
    monkeypatch.setattr(app.state.worker, "find_ffmpeg", lambda: None)
    return client
