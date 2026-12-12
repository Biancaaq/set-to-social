from __future__ import annotations

import hashlib
import hmac
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.config import InstagramSettings
from app.instagram import clear_seen_message_ids, process_story_mentions
from app.instagram_tokens import (
    InvalidInviteTokenError,
    build_invite_url,
    create_invite_token,
    verify_invite_token,
)
from app.main import app
from app.routes import instagram as instagram_routes

client = TestClient(app)


class FakeInstagramClient:
    def __init__(self, usernames: dict[str, str]) -> None:
        self._usernames = usernames
        self.fetched_ids: list[str] = []
        self.sent_messages: list[tuple[str, str]] = []

    async def fetch_username(self, igsid: str) -> str:
        self.fetched_ids.append(igsid)
        return self._usernames[igsid]

    async def send_dm(self, recipient_igsid: str, text: str) -> None:
        self.sent_messages.append((recipient_igsid, text))


def _make_settings(**overrides: object) -> InstagramSettings:
    defaults: dict[str, object] = {
        "app_secret": "test-app-secret",
        "webhook_verify_token": "test-verify-token",
        "access_token": "test-access-token",
        "account_id": "17841400000000000",
        "graph_api_version": "v27.0",
        "app_base_url": "https://set-to-social.thrivesolution.ro",
        "invite_path": "/signup",
        "invite_secret": "test-invite-secret",
        "invite_ttl_seconds": 3600,
    }
    defaults.update(overrides)
    return InstagramSettings(**defaults)  # type: ignore[arg-type]


def _sign_body(raw_body: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _story_mention_payload(
    *,
    sender_id: str = "1234567890",
    mid: str = "mid.story.1",
    is_echo: bool = False,
    attachment_type: str = "story_mention",
    media_url: str = "https://scontent.cdninstagram.com/ephemeral-story.mp4",
) -> dict[str, object]:
    return {
        "object": "instagram",
        "entry": [
            {
                "id": "17841400000000000",
                "time": 1765536000000,
                "messaging": [
                    {
                        "sender": {"id": sender_id},
                        "recipient": {"id": "17841400000000000"},
                        "timestamp": 1765535999000,
                        "message": {
                            "mid": mid,
                            "is_echo": is_echo,
                            "attachments": [
                                {
                                    "type": attachment_type,
                                    "payload": {"url": media_url},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


@pytest.fixture(autouse=True)
def _reset_dedupe_cache() -> None:
    clear_seen_message_ids()


def test_webhook_verification_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", _make_settings)

    response = client.get(
        "/api/webhooks/instagram",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "test-verify-token",
            "hub.challenge": "987654321",
        },
    )

    assert response.status_code == 200
    assert response.text == "987654321"
    assert response.headers["content-type"].startswith("text/plain")


def test_webhook_verification_rejects_wrong_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", _make_settings)

    response = client.get(
        "/api/webhooks/instagram",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "wrong-token",
            "hub.challenge": "987654321",
        },
    )

    assert response.status_code == 403


def test_webhook_verification_returns_503_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        instagram_routes,
        "get_instagram_settings",
        lambda: _make_settings(webhook_verify_token=""),
    )

    response = client.get(
        "/api/webhooks/instagram",
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "anything",
            "hub.challenge": "123",
        },
    )

    assert response.status_code == 503


def test_webhook_post_rejects_invalid_signature(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", _make_settings)
    raw = json.dumps(_story_mention_payload()).encode("utf-8")

    response = client.post(
        "/api/webhooks/instagram",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": "sha256=deadbeef",
        },
    )

    assert response.status_code == 403


def test_webhook_post_queues_story_mention_and_sends_signed_link(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings()
    from contextlib import closing

    from app import db

    with closing(db.connect(client.app.state.db_path)) as conn, conn:
        conn.execute(
            "INSERT INTO instagram_reply VALUES (1, ?)",
            ("Custom automated reply",),
        )
    fake_client = FakeInstagramClient({"1234567890": "festival_fan"})

    async def fake_processor(events, passed_settings, *, db_path=None) -> None:  # type: ignore[no-untyped-def]
        await process_story_mentions(
            events, passed_settings, client=fake_client, db_path=db_path
        )

    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)
    monkeypatch.setattr(instagram_routes, "process_story_mentions", fake_processor)

    payload = _story_mention_payload()
    raw = json.dumps(payload).encode("utf-8")
    response = client.post(
        "/api/webhooks/instagram",
        content=raw,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": _sign_body(raw, settings.app_secret),
        },
    )

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "queued": 1}
    assert fake_client.fetched_ids == ["1234567890"]
    assert len(fake_client.sent_messages) == 1

    recipient, text = fake_client.sent_messages[0]
    assert recipient == "1234567890"
    assert "@festival_fan" in text
    assert text.startswith("Custom automated reply")
    with closing(db.connect(client.app.state.db_path)) as conn:
        row = conn.execute("SELECT * FROM instagram_participants").fetchone()
        assert row["username"] == "festival_fan"
        assert row["last_mention_at"]
        assert row["registered_at"] is None
    assert "scontent.cdninstagram.com" not in text

    url_part = text.split(": ")[-1]
    parsed = urlsplit(url_part)
    assert parsed.scheme == "https"
    assert parsed.netloc == "set-to-social.thrivesolution.ro"
    assert parsed.path == "/signup"
    token = parse_qs(parsed.query)["ig_token"][0]

    invite_response = client.get("/api/instagram/invite", params={"token": token})
    assert invite_response.status_code == 200
    body = invite_response.json()
    assert body["username"] == "festival_fan"
    assert isinstance(body["expires_at"], int)


def test_webhook_post_ignores_non_mention_and_echo_events(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings()
    fake_client = FakeInstagramClient({"1234567890": "festival_fan"})

    async def fake_processor(events, passed_settings, *, db_path=None) -> None:  # type: ignore[no-untyped-def]
        await process_story_mentions(
            events, passed_settings, client=fake_client, db_path=db_path
        )

    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)
    monkeypatch.setattr(instagram_routes, "process_story_mentions", fake_processor)

    for payload in (
        _story_mention_payload(attachment_type="image"),
        _story_mention_payload(is_echo=True),
    ):
        raw = json.dumps(payload).encode("utf-8")
        response = client.post(
            "/api/webhooks/instagram",
            content=raw,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": _sign_body(raw, settings.app_secret),
            },
        )
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "queued": 0}

    assert fake_client.sent_messages == []


def test_webhook_post_deduplicates_repeated_message_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings()
    fake_client = FakeInstagramClient({"1234567890": "festival_fan"})

    async def fake_processor(events, passed_settings, *, db_path=None) -> None:  # type: ignore[no-untyped-def]
        await process_story_mentions(
            events, passed_settings, client=fake_client, db_path=db_path
        )

    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)
    monkeypatch.setattr(instagram_routes, "process_story_mentions", fake_processor)

    raw = json.dumps(_story_mention_payload(mid="mid.duplicate.1")).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": _sign_body(raw, settings.app_secret),
    }

    first = client.post("/api/webhooks/instagram", content=raw, headers=headers)
    second = client.post("/api/webhooks/instagram", content=raw, headers=headers)

    assert first.status_code == 200
    assert second.status_code == 200
    assert len(fake_client.sent_messages) == 1


def test_invite_endpoint_rejects_tampered_and_expired_tokens(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _make_settings()
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)

    token = create_invite_token(
        "123", "artist_one", settings.invite_secret, ttl_seconds=60, now=1000
    )
    assert (
        verify_invite_token(token, settings.invite_secret, now=1050).username
        == "artist_one"
    )

    with pytest.raises(InvalidInviteTokenError):
        verify_invite_token(token, settings.invite_secret, now=1061)

    tampered = f"{token[:-1]}{'A' if token[-1] != 'A' else 'B'}"
    response = client.get("/api/instagram/invite", params={"token": tampered})
    assert response.status_code == 400

    expired_token = create_invite_token(
        "123", "artist_one", settings.invite_secret, ttl_seconds=1, now=1
    )
    expired_response = client.get(
        "/api/instagram/invite", params={"token": expired_token}
    )
    assert expired_response.status_code == 400


def test_build_invite_url_preserves_existing_query() -> None:
    url = build_invite_url("https://example.com/", "signup?event=untold", "abc.def")
    assert url == "https://example.com/signup?event=untold&ig_token=abc.def"


def test_ignore_other_account(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _make_settings(account_id="999")
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)
    body = json.dumps(_story_mention_payload()).encode()
    response = client.post(
        "/api/webhooks/instagram",
        content=body,
        headers={"X-Hub-Signature-256": _sign_body(body, settings.app_secret)},
    )
    assert response.json()["queued"] == 0


def test_expiry_boundary_and_unicode() -> None:
    token = create_invite_token("123", "test", "secret", 60, now=100)
    for value in (token, "é.sig", "abc.é"):
        with pytest.raises(InvalidInviteTokenError):
            verify_invite_token(value, "secret", now=160)


def test_confirm_persists_only_after_explicit_action(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextlib import closing

    from app import db

    settings = _make_settings()
    monkeypatch.setattr(instagram_routes, "get_instagram_settings", lambda: settings)
    token = create_invite_token("user-1", "storyfan", settings.invite_secret, 3600)
    body = {"token": token}
    assert (
        client.post("/api/instagram/invite/preview", json=body).json()["username"]
        == "storyfan"
    )
    with closing(db.connect(client.app.state.db_path)) as conn:
        assert (
            conn.execute("SELECT COUNT(*) FROM instagram_participants").fetchone()[0]
            == 0
        )
        assert (
            client.post(
                "/api/instagram/invite/confirm", json={"token": token + "x"}
            ).status_code
            == 400
        )
        assert client.post("/api/instagram/invite/confirm", json=body).json() == {
            "username": "storyfan"
        }
        first = conn.execute(
            "SELECT registered_at FROM instagram_participants"
        ).fetchone()[0]
        assert first
        assert (
            client.post("/api/instagram/invite/confirm", json=body).status_code == 200
        )
        assert [
            row[0]
            for row in conn.execute("SELECT registered_at FROM instagram_participants")
        ] == [first]


def test_dm_verification_uses_signed_webhook_and_one_time_code(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import instagram_verification

    settings = _make_settings()
    for name in ("app_secret", "invite_secret", "access_token", "account_id"):
        monkeypatch.setenv("INSTAGRAM_" + name.upper(), getattr(settings, name))
    fake = FakeInstagramClient({"wrong": "someone_else", "right": "festival_fan"})
    monkeypatch.setattr(instagram_verification, "InstagramClient", lambda _: fake)

    base = "/api/instagram/verification"
    challenge = client.post(base + "/start", json={"username": "@Festival_Fan"}).json()

    def incoming(sender: str, *, signed: bool = True):
        raw = json.dumps(
            {
                "object": "instagram",
                "entry": [
                    {
                        "messaging": [
                            {
                                "sender": {"id": sender},
                                "recipient": {"id": settings.account_id},
                                "message": {"text": challenge["phrase"]},
                            }
                        ]
                    }
                ],
            }
        ).encode()
        sig = _sign_body(raw, settings.app_secret) if signed else "sha256=invalid"
        return client.post(
            "/api/webhooks/instagram", content=raw, headers={"X-Hub-Signature-256": sig}
        )

    assert incoming("right", signed=False).status_code == 403
    assert incoming("wrong").status_code == 200
    assert not fake.sent_messages
    assert incoming("right").status_code == 200
    assert incoming("right").status_code == 200
    [(recipient, message)] = fake.sent_messages
    assert recipient == "right"
    code = message.split("code is ")[1][:6]
    assert len(code) == 6 and code.isdigit()
    response = client.post(
        base + "/confirm", json={"key": challenge["key"], "code": code}
    )
    assert response.status_code == 200
    invite = verify_invite_token(response.json()["token"], settings.invite_secret)
    assert (invite.igsid, invite.username) == ("right", "festival_fan")
    assert (
        client.post(
            base + "/confirm", json={"key": challenge["key"], "code": code}
        ).status_code
        == 400
    )
