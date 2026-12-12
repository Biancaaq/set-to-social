import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import staff_auth
from app.main import app


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("SETTOSOCIAL_DATA_DIR", str(tmp_path))
    # A developer's own demo setting must not change what the tests see.
    monkeypatch.delenv("SETTOSOCIAL_DEMO_MODE", raising=False)
    # No ffmpeg, so the background worker leaves clips alone. test_worker.py runs the
    # worker itself.
    monkeypatch.setenv("SETTOSOCIAL_FFMPEG", str(tmp_path / "no-ffmpeg.exe"))
    with TestClient(app, base_url="https://testserver") as c:
        yield c


@pytest.fixture
def staff(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """A client signed in to the admin dashboard."""
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", "test-owner@example.org")
    monkeypatch.setattr(
        staff_auth,
        "verify_firebase",
        lambda _: staff_auth.Identity(
            "test-owner",
            "test-owner@example.org",
            int(time.time()) + 3600,
        ),
    )
    res = client.post("/api/admin/session", headers={"Authorization": "Bearer test-id"})
    assert res.status_code == 200
    # The dashboard only offers a video when the server has ffmpeg.
    monkeypatch.setattr(app.state.worker, "find_ffmpeg", lambda: None)
    return client
