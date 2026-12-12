import json

import pytest
from fastapi.testclient import TestClient

from app.sync.report import result_path
from tests.test_admin import DASHBOARD, add_clip, request_video

LOCAL = {"host": "localhost:8000"}
SESSION = "/api/admin/session"


@pytest.fixture
def demo(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setitem(client.app.state._state, "local_demo", True)
    return client


def test_off_by_default(client: TestClient) -> None:
    assert client.get("/api/admin/events", headers=LOCAL).status_code == 401
    assert client.get(SESSION, headers=LOCAL).status_code == 401


@pytest.mark.parametrize("value", ["0", "", "no", "off", "false", "2"])
def test_other_values_are_off(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SETTOSOCIAL_DEMO_MODE", value)
    assert client.get("/api/admin/events", headers=LOCAL).status_code == 401


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "Yes", "on"])
def test_environment_cannot_enable_demo_in_production(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SETTOSOCIAL_DEMO_MODE", value)
    assert client.get("/api/admin/events", headers=LOCAL).status_code == 401


@pytest.mark.parametrize(
    "host", ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LocalHost"]
)
def test_local_get_acts_as_a_local_owner(demo: TestClient, host: str) -> None:
    assert demo.get("/api/admin/events", headers={"host": host}).status_code == 200
    res = demo.get(SESSION, headers={"host": host})
    assert res.status_code == 200
    assert res.json() == {
        "email": "demo@localhost",
        "role": "owner",
        "can_edit": True,
        "can_manage_access": True,
    }
    assert res.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize(
    "origin", ["http://localhost:5173", "http://127.0.0.1:5173", "http://[::1]:5173"]
)
def test_local_post_from_the_dev_server(demo: TestClient, origin: str) -> None:
    res = demo.put(
        "/api/admin/sync/clips/" + "ab" * 16 + "/nudge",
        json={"nudge_ms": 0},
        headers={**LOCAL, "origin": origin},
    )
    assert res.status_code == 404  # past the access check: there is no such clip


@pytest.mark.parametrize(
    "headers",
    [
        {"host": "set-to-social.thrivesolution.ro"},
        {"host": "testserver"},
        {"host": "localhost.evil.com"},
        {"host": "evil.com@localhost"},
        {"host": "localhost:abc"},
        {"host": "localhost/x"},
        {"host": "[::1"},
        {"host": ""},
        {**LOCAL, "origin": "https://evil.com"},
        {**LOCAL, "origin": "http://localhost.evil.com:5173"},
        {**LOCAL, "origin": "http://evil.com@localhost"},
        {**LOCAL, "origin": "null"},
        {**LOCAL, "origin": ""},
        {**LOCAL, "origin": "http://localhost:bad"},
        {**LOCAL, "cf-connecting-ip": "203.0.113.5"},
        {**LOCAL, "cf-ray": "abc-LHR"},
    ],
)
def test_unsafe_requests_are_refused(demo: TestClient, headers: dict) -> None:
    assert demo.get("/api/admin/events", headers=headers).status_code == 401
    assert demo.get(SESSION, headers=headers).status_code == 401
    res = demo.put(
        "/api/admin/sync/clips/" + "ab" * 16 + "/nudge",
        json={"nudge_ms": 0},
        headers=headers,
    )
    assert res.status_code in {401, 403}


def test_a_real_session_wins_over_demo(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(staff.app.state._state, "local_demo", True)
    res = staff.get(SESSION, headers=LOCAL)
    assert res.json()["email"] == "test-owner@example.org"
    # A real session keeps the origin check even in demo mode.
    res = staff.put(
        "/api/admin/sync/clips/" + "ab" * 16 + "/nudge",
        json={"nudge_ms": 0},
        headers={**LOCAL, "origin": "http://localhost:5173"},
    )
    assert res.status_code == 403


def test_a_suspended_session_does_not_fall_back_to_demo(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import closing

    from app.db import connect
    from app.main import app

    monkeypatch.setitem(staff.app.state._state, "local_demo", True)
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", "")
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "INSERT INTO staff_blocks (email, status, changed_by, updated_at)"
            " VALUES ('test-owner@example.org', 'suspended', 'x', 'now')"
        )
        conn.commit()
    assert staff.get(SESSION, headers=LOCAL).status_code == 403


def test_each_clip_is_a_camera(demo: TestClient, monkeypatch) -> None:
    add_clip(demo, "c1", 1)
    add_clip(demo, "c2", 1)
    monkeypatch.setattr(demo.app.state.worker, "find_ffmpeg", lambda: "ffmpeg")
    res = demo.get(DASHBOARD, headers=LOCAL)
    assert res.json()["blocked"] is None
    assert demo.post(f"{DASHBOARD}/renders", headers=LOCAL).status_code == 201


def test_one_clip_is_still_not_enough(demo: TestClient, monkeypatch) -> None:
    add_clip(demo, "c1", 1)
    monkeypatch.setattr(demo.app.state.worker, "find_ffmpeg", lambda: "ffmpeg")
    blocked = demo.get(DASHBOARD, headers=LOCAL).json()["blocked"]
    assert "2 uploads" in blocked


def test_one_person_is_not_enough_when_demo_is_off(
    staff: TestClient, monkeypatch
) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 1)
    assert (
        "different people"
        in request_video(staff, monkeypatch).json()["detail"]["message"]
    )


def sync_summary(client: TestClient) -> dict:
    return client.get(DASHBOARD).json()["sync"]


def test_sync_summary_before_any_run(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    assert sync_summary(staff) == {
        "running": False,
        "done": 0,
        "total": 0,
        "error": None,
        "has_reference": False,
        "generated_at": None,
        "placed": 0,
        "unsynced": 0,
        "pending": 1,
    }


def test_sync_summary_after_a_run(staff: TestClient, tmp_path) -> None:
    from contextlib import closing

    from app.db import connect
    from app.main import app

    for i, person in enumerate([1, 1, 2, 2], 1):
        add_clip(staff, f"c{i}", person)
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE clips SET status = 'synced' WHERE id IN ('c1', 'c2')")
        conn.execute("UPDATE clips SET status = 'unsynced' WHERE id = 'c3'")
        conn.commit()
    path = result_path(tmp_path, 1)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"generated_at": "2026-01-02T03:04:05+00:00"}))

    summary = sync_summary(staff)

    assert summary["generated_at"] == "2026-01-02T03:04:05+00:00"
    assert (summary["placed"], summary["unsynced"], summary["pending"]) == (2, 1, 1)


def test_sync_summary_tolerates_an_unreadable_result(
    staff: TestClient, tmp_path
) -> None:
    path = result_path(tmp_path, 1)
    path.parent.mkdir(parents=True)
    path.write_text("{not json")
    assert sync_summary(staff)["generated_at"] is None
