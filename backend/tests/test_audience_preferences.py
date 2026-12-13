import time

import pytest
from fastapi.testclient import TestClient

from app import audience_preferences, upload_auth
from app.staff_auth import Identity

PATH = "/api/me/audience-preferences"


def headers(uid: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {uid}"}


@pytest.fixture
def verified(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        upload_auth,
        "verify_firebase_identity",
        lambda token, _providers: Identity(
            token, f"{token}@example.test", int(time.time()) + 3600
        ),
    )


def test_optional_defaults_and_identity_required(client: TestClient, verified: None):
    assert client.get(PATH).status_code == 401
    assert (
        client.put(PATH, json={"age_band": None, "marketing_opt_in": True}).status_code
        == 401
    )
    res = client.get(PATH, headers=headers("a"))
    assert res.status_code == 200
    assert res.headers["cache-control"] == "private, no-store"
    assert res.json() == {"age_band": None, "marketing_opt_in": False}


def test_consent_is_account_scoped_and_revocable(
    client: TestClient, verified: None, monkeypatch: pytest.MonkeyPatch
):
    set_at = iter(["initial", "age edit", "withdrawn", "opted in again"])
    monkeypatch.setattr(audience_preferences, "now", lambda: next(set_at))
    on = {"age_band": "18-24", "marketing_opt_in": True}
    res = client.put(PATH, headers=headers("a"), json=on)
    assert res.status_code == 200 and res.json() == on
    assert res.headers["cache-control"] == "private, no-store"
    assert client.get(PATH, headers=headers("b")).json() == {
        "age_band": None,
        "marketing_opt_in": False,
    }
    assert (
        client.put(
            PATH, headers=headers("a"), json=on | {"age_band": "25-34"}
        ).status_code
        == 200
    )
    import sqlite3

    with sqlite3.connect(client.app.state.db_path) as db:
        assert db.execute(
            "SELECT consented_at FROM audience_preferences"
        ).fetchone() == ("initial",)
    off = {"age_band": None, "marketing_opt_in": False}
    assert client.put(PATH, headers=headers("a"), json=off).json() == off
    assert client.get(PATH, headers=headers("a")).json() == off
    with sqlite3.connect(client.app.state.db_path) as db:
        assert db.execute(
            "SELECT consent_version, consented_at FROM audience_preferences"
        ).fetchone() == (None, None)
    assert client.put(PATH, headers=headers("a"), json=on).json() == on
    with sqlite3.connect(client.app.state.db_path) as db:
        assert db.execute(
            "SELECT consented_at FROM audience_preferences"
        ).fetchone() == ("opted in again",)


@pytest.mark.parametrize(
    "data",
    [
        {"age_band": "13-17", "marketing_opt_in": True},
        {"age_band": "1998-06-03", "marketing_opt_in": False},
        {"age_band": None, "marketing_opt_in": "true"},
        {"age_band": None, "marketing_opt_in": True, "uid": "other"},
    ],
)
def test_rejects_noncanonical_values(client: TestClient, verified: None, data: dict):
    assert client.put(PATH, headers=headers("a"), json=data).status_code == 422


def test_rejects_expired_token(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(
        upload_auth,
        "verify_firebase_identity",
        lambda *_: Identity("a", "a@example.test", int(time.time()) - 1),
    )
    assert client.get(PATH, headers=headers("a")).status_code == 401
