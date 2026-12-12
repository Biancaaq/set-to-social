import pytest
from fastapi.testclient import TestClient

from tests.test_admin import DASHBOARD, add_clip, fake_worker, new_draft, renders_as

LOCAL = {"host": "localhost:8000"}
SESSION = "/api/admin/session"


@pytest.fixture
def local(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setitem(client.app.state._state, "local", True)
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
def test_environment_cannot_enable_local_access_in_production(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SETTOSOCIAL_DEMO_MODE", value)
    assert client.get("/api/admin/events", headers=LOCAL).status_code == 401


@pytest.mark.parametrize(
    "host", ["localhost", "localhost:8000", "127.0.0.1:8000", "[::1]:8000", "LocalHost"]
)
def test_local_get_acts_as_a_local_owner(local: TestClient, host: str) -> None:
    assert local.get("/api/admin/events", headers={"host": host}).status_code == 200
    res = local.get(SESSION, headers={"host": host})
    assert res.status_code == 200
    assert res.json() == {
        "email": "local@localhost",
        "role": "owner",
        "can_edit": True,
        "can_manage_access": True,
    }
    assert res.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize(
    "origin", ["http://localhost:5173", "http://127.0.0.1:5173", "http://[::1]:5173"]
)
def test_local_post_from_the_dev_server(local: TestClient, origin: str) -> None:
    res = local.put(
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
def test_unsafe_requests_are_refused(local: TestClient, headers: dict) -> None:
    assert local.get("/api/admin/events", headers=headers).status_code == 401
    assert local.get(SESSION, headers=headers).status_code == 401
    res = local.put(
        "/api/admin/sync/clips/" + "ab" * 16 + "/nudge",
        json={"nudge_ms": 0},
        headers=headers,
    )
    assert res.status_code in {401, 403}


def test_a_real_session_wins_over_local_access(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(staff.app.state._state, "local", True)
    res = staff.get(SESSION, headers=LOCAL)
    assert res.json()["email"] == "test-owner@example.org"
    # A real session keeps the origin check even on the local app.
    res = staff.put(
        "/api/admin/sync/clips/" + "ab" * 16 + "/nudge",
        json={"nudge_ms": 0},
        headers={**LOCAL, "origin": "http://localhost:5173"},
    )
    assert res.status_code == 403


def test_a_suspended_session_does_not_fall_back_to_local_access(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import closing

    from app.db import connect
    from app.main import app

    monkeypatch.setitem(staff.app.state._state, "local", True)
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", "")
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "INSERT INTO staff_blocks (email, status, changed_by, updated_at)"
            " VALUES ('test-owner@example.org', 'suspended', 'x', 'now')"
        )
        conn.commit()
    assert staff.get(SESSION, headers=LOCAL).status_code == 403


def test_each_clip_is_a_camera(local: TestClient) -> None:
    add_clip(local, "c1", 1)
    add_clip(local, "c2", 1)
    assert local.get(DASHBOARD, headers=LOCAL).json()["blocked"] is None
    # The local worker tells the pipeline the same.
    seen = []

    def plan_drafts(*args, local):
        seen.append(local)
        return []

    assert fake_worker(plan_drafts=plan_drafts, local=True).process_one() is True
    render_id = new_draft()
    local.post(f"/api/admin/renders/{render_id}/finish", headers=LOCAL)

    def render_chosen(*args, local):
        seen.append(local)
        return renders_as(b"v")(*args, local=local)

    fake_worker(render_chosen=render_chosen, local=True).process_one()
    assert seen == [True, True]


def test_one_clip_is_still_not_enough(local: TestClient) -> None:
    add_clip(local, "c1", 1)
    blocked = local.get(DASHBOARD, headers=LOCAL).json()["blocked"]
    assert "2 uploads" in blocked
