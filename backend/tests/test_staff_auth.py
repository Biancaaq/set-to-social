from __future__ import annotations

import base64
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app import staff_auth

OWNER = "first-owner@example.org"
VISITOR = "visitor@example.org"
SETUP_OWNERS = f"{OWNER},second@example.org,third@example.org,fourth@example.org"


def login(client: TestClient, email: str):
    return client.post(
        "/api/admin/session", headers={"Authorization": f"Bearer {email}"}
    )


@pytest.fixture
def firebase(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", SETUP_OWNERS)
    monkeypatch.setattr(
        staff_auth,
        "verify_firebase",
        lambda email: staff_auth.Identity(
            "firebase-uid", email.lower(), int(time.time()) + 600
        ),
    )


def test_anonymous_and_legacy_key_never_bypass(client: TestClient):
    assert client.get("/api/admin/overview").status_code == 401
    assert client.get("/api/admin/events").status_code == 401
    assert client.post("/api/admin/login", json={"key": "old-key"}).status_code in {
        404,
        405,
    }
    client.cookies.set(staff_auth.COOKIE, "x" * 43)
    assert client.get("/api/admin/overview").status_code == 401


def test_google_visitor_can_only_read_sanitized_live_counts(
    client: TestClient, firebase
):
    from tests.test_admin import add_clip

    add_clip(client, "private-clip", 1)
    response = login(client, VISITOR)
    assert response.json()["role"] == "viewer"
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
    summary = client.get("/api/admin/overview")
    assert summary.status_code == 200 and summary.json()["events"][0]["received"] == 1
    assert "private-clip" not in summary.text and "@ana" not in summary.text
    for route in [
        "/events",
        "/events/FestivalMainStage",
        "/access",
        "/clips/private-clip/preview",
    ]:
        assert client.get("/api/admin" + route).status_code == 403
    assert (
        client.post(
            "/api/admin/access", json={"email": VISITOR, "role": "admin"}
        ).status_code
        == 403
    )
    assert client.post("/api/admin/events/FestivalMainStage/renders").status_code == 403


def test_owner_can_grant_or_downgrade_and_admins_run_the_event(
    client: TestClient, firebase
):
    assert login(client, OWNER).json()["can_manage_access"] is True
    assert (
        client.post(
            "/api/admin/access", json={"email": VISITOR, "role": "owner"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/admin/access", json={"email": OWNER, "role": "user"}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/admin/access",
            headers={"Origin": "https://not-our-site.example"},
            json={"email": VISITOR, "role": "admin"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/admin/access", json={"email": VISITOR.upper(), "role": "admin"}
        ).status_code
        == 200
    )
    roster = client.get("/api/admin/access").json()
    assert roster["owners"] == sorted(SETUP_OWNERS.split(","))
    assert roster["people"] == [{"email": VISITOR, "role": "admin", "status": "active"}]
    owner_cookie = client.cookies.get(staff_auth.COOKIE)
    # A separate browser keeps its own session. For this fixture, remove its cookie
    # before signing in as the other test account.
    client.cookies.clear()
    assert login(client, VISITOR).json()["role"] == "admin"
    admin_cookie = client.cookies.get(staff_auth.COOKIE)
    assert client.get("/api/admin/events/FestivalMainStage").status_code == 200
    # An admin may request a video; it fails here for lack of clips, not for lack of role.
    assert client.post("/api/admin/events/FestivalMainStage/renders").status_code == 409
    assert (
        client.post(
            "/api/admin/access", json={"email": "other@example.org", "role": "admin"}
        ).status_code
        == 403
    )
    client.cookies.clear()
    client.cookies.set(staff_auth.COOKIE, owner_cookie)
    assert (
        client.post(
            "/api/admin/access", json={"email": VISITOR, "role": "user"}
        ).status_code
        == 200
    )
    client.cookies.clear()
    client.cookies.set(staff_auth.COOKIE, admin_cookie)
    assert client.get("/api/admin/events/FestivalMainStage").status_code == 403
    assert client.get("/api/admin/overview").json()["role"] == "user"


def test_logout_invalidates_a_replayed_session(client: TestClient, firebase):
    login(client, OWNER)
    cookie = client.cookies.get(staff_auth.COOKIE)
    assert client.post("/api/admin/logout").status_code == 200
    client.cookies.set(staff_auth.COOKIE, cookie)
    assert client.get("/api/admin/overview").status_code == 401


def test_firebase_verifies_the_token_and_email(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("SETTOSOCIAL_FIREBASE_WEB_API_KEY", "test-key")
    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", OWNER)

    def jwt(**extra):
        payload = {
            "aud": staff_auth.PROJECT,
            "iss": f"https://securetoken.google.com/{staff_auth.PROJECT}",
            "sub": "uid",
            "exp": int(time.time()) + 300,
            "firebase": {"sign_in_provider": "google.com"},
            **extra,
        }
        middle = (
            base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
        )
        return f"test.{middle}.test"

    verified = False
    response_status = 200

    def firebase_lookup(url, **options):
        assert url == staff_auth.FIREBASE_LOOKUP
        assert options["json"]["idToken"].startswith("test.")
        return httpx.Response(
            response_status,
            json={
                "users": [{"localId": "uid", "email": OWNER, "emailVerified": verified}]
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(staff_auth.httpx, "post", firebase_lookup)

    def submit(token):
        return client.post(
            "/api/admin/session", headers={"Authorization": f"Bearer {token}"}
        )

    assert submit(jwt(aud="other-project")).status_code == 401
    assert submit(jwt(firebase={"sign_in_provider": "password"})).status_code == 401
    assert submit(jwt()).status_code == 401
    verified = True
    response_status = 400
    assert submit(jwt()).status_code == 401
    response_status = 200
    assert submit(jwt()).json()["role"] == "owner"


def test_all_four_permanent_owners_reject_every_management_action(
    client: TestClient, firebase
):
    assert login(client, OWNER).json()["role"] == "owner"
    for address in SETUP_OWNERS.split(","):
        for action in ("grant", "suspend", "restore", "remove"):
            body = {"email": address.upper(), "action": action}
            if action == "grant":
                body["role"] = "user"
            assert client.post("/api/admin/access", json=body).status_code == 409
    assert client.get("/api/admin/access").json()["owners"] == sorted(
        SETUP_OWNERS.split(",")
    )


def test_suspend_restore_and_remove_revoke_sessions_and_allow_explicit_regrant(
    client: TestClient, firebase
):
    login(client, OWNER)
    owner_cookie = client.cookies.get(staff_auth.COOKIE)

    def use(cookie):
        client.cookies.clear()
        if cookie:
            client.cookies.set(staff_auth.COOKIE, cookie)

    def manage(action, **extra):
        return client.post(
            "/api/admin/access", json={"email": VISITOR, "action": action, **extra}
        )

    assert manage("grant", role="admin").json()["status"] == "active"
    use(None)
    assert login(client, VISITOR).json()["role"] == "admin"
    visitor_cookie = client.cookies.get(staff_auth.COOKIE)
    assert manage("suspend").status_code == 403
    assert manage("remove").status_code == 403

    use(owner_cookie)
    assert manage("suspend").json()["status"] == "suspended"
    assert client.get("/api/admin/access").json()["people"][0]["status"] == "suspended"
    assert manage("grant", role="user").status_code == 409
    use(visitor_cookie)
    assert client.get("/api/admin/overview").status_code == 401
    assert login(client, VISITOR).status_code == 403

    use(owner_cookie)
    assert manage("restore").json() == {
        "email": VISITOR,
        "role": "admin",
        "status": "active",
    }
    use(None)
    assert login(client, VISITOR).json()["role"] == "admin"
    new_cookie = client.cookies.get(staff_auth.COOKIE)
    assert new_cookie != visitor_cookie

    use(owner_cookie)
    assert manage("remove").json()["status"] == "removed"
    assert client.get("/api/admin/access").json()["people"] == []
    use(new_cookie)
    assert client.get("/api/admin/events").status_code == 401
    assert login(client, VISITOR).status_code == 403

    use(owner_cookie)
    assert manage("grant", role="user").json()["status"] == "active"
    use(None)
    assert login(client, VISITOR).json()["role"] == "user"
    assert client.get("/api/admin/overview").status_code == 200


def test_instagram_access_and_reply_editing(client: TestClient, firebase):
    endpoint = "/api/admin/instagram"
    assert client.get(endpoint).status_code == 401
    login(client, VISITOR)
    assert client.get(endpoint).status_code == 403
    assert client.put(endpoint, json={"message": "Hello"}).status_code == 403

    login(client, OWNER)
    assert client.put(endpoint, json={"message": "   "}).status_code == 422
    assert (
        client.put(endpoint, json={"message": "Thanks for your Story!"}).status_code
        == 200
    )
    assert client.get(endpoint).json()["message"] == "Thanks for your Story!"
