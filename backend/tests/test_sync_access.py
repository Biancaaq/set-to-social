"""Who may use the sync screen: staff admins and owners, like the rest of /api/admin."""

import time
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import db, staff_auth
from app.db import DEMO_EVENT
from app.main import app

HASHTAG = DEMO_EVENT[1]
OWNER = "owner@example.org"
ADMIN = "admin@example.org"
USER = "user@example.org"
VISITOR = "visitor@example.org"
STATUS = f"/api/admin/sync/events/{HASHTAG}/status"
RESULTS = f"/api/admin/sync/events/{HASHTAG}/results"


@pytest.fixture
def people(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", OWNER)
    monkeypatch.setattr(
        staff_auth,
        "verify_firebase",
        lambda email: staff_auth.Identity("uid", email, int(time.time()) + 600),
    )
    with closing(db.connect(app.state.db_path)) as conn:
        for email, role in ((ADMIN, "admin"), (USER, "user")):
            conn.execute(
                "INSERT INTO staff_grants (email, role, granted_by, updated_at)"
                " VALUES (?, ?, ?, ?)",
                (email, role, OWNER, db.now()),
            )
        conn.commit()
    return client


def sign_in(client: TestClient, email: str) -> None:
    client.cookies.clear()
    res = client.post(
        "/api/admin/session", headers={"Authorization": f"Bearer {email}"}
    )
    assert res.status_code == 200


def test_nobody_signed_out_reaches_sync(client: TestClient) -> None:
    assert client.get(STATUS).status_code == 401
    assert client.get(RESULTS).status_code == 401
    assert client.put(f"{STATUS[:-7]}/reference", content=b"x").status_code == 401


@pytest.mark.parametrize("email", [VISITOR, USER])
def test_people_without_an_admin_role_are_turned_away(
    people: TestClient, email: str
) -> None:
    sign_in(people, email)

    assert people.get(STATUS).status_code == 403
    assert people.get(RESULTS).status_code == 403
    assert people.delete(f"{STATUS[:-7]}/reference").status_code == 403


@pytest.mark.parametrize("email", [ADMIN, OWNER])
def test_admins_and_owners_can_read_and_change_sync(
    people: TestClient, email: str
) -> None:
    sign_in(people, email)
    reference = f"{STATUS[:-7]}/reference"

    assert people.get(STATUS).status_code == 200
    assert people.put(reference, content=b"audio").status_code == 204
    assert people.delete(reference).status_code == 204


def test_only_an_owner_still_manages_who_is_an_admin(people: TestClient) -> None:
    sign_in(people, ADMIN)

    res = people.post("/api/admin/access", json={"email": VISITOR, "role": "admin"})

    assert res.status_code == 403
