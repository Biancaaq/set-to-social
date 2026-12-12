import sqlite3
import struct
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, media, uploads
from app.main import app

EVENT = "FestivalMainStage"
FAN = "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c"
OTHER_FAN = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"


def box(kind: bytes, content: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(content), kind) + content


def fake_mp4(seconds: float, moov_last: bool = True, version: int = 0) -> bytes:
    """A file with the boxes a real MP4 has, enough for the duration to be read."""
    timescale = 1000
    if version == 1:
        mvhd = bytes([1, 0, 0, 0]) + struct.pack(
            ">QQIQ", 0, 0, timescale, int(seconds * timescale)
        )
    else:
        mvhd = bytes(4) + struct.pack(
            ">IIII", 0, 0, timescale, int(seconds * timescale)
        )
    ftyp = box(b"ftyp", b"isom" + bytes(4) + b"isommp41")
    mdat = box(b"mdat", bytes(4096))
    moov = box(b"moov", box(b"mvhd", mvhd + bytes(80)))
    return ftyp + (mdat + moov if moov_last else moov + mdat)


def start(client: TestClient, data: bytes, **overrides) -> dict:
    body = {
        "device_id": FAN,
        "handle": "festival_fan",
        "consent": True,
        "consent_version": uploads.CONSENT_VERSION,
        "filename": "IMG_0001.MOV",
        "size": len(data),
        "duration_s": 10.0,
    } | overrides
    return client.post(f"/api/events/{EVENT}/clips", json=body)


def send(client: TestClient, started: dict, data: bytes, offset: int):
    return client.patch(
        f"/api/clips/{started['clip_id']}/upload",
        content=data,
        headers={
            "Authorization": f"Bearer {started['token']}",
            "Upload-Offset": str(offset),
        },
    )


def test_event_info(client: TestClient) -> None:
    res = client.get("/api/events/festivalmainstage")
    assert res.status_code == 200
    assert res.json()["hashtag"] == EVENT

    assert client.get("/api/events/Nope").status_code == 404


def test_upload_in_chunks(client: TestClient, tmp_path: Path) -> None:
    data = fake_mp4(12.5)
    started = start(client, data).json()
    assert started["offset"] == 0

    first = send(client, started, data[:1000], 0).json()
    assert first == first | {"offset": 1000, "status": "uploading"}

    done = send(client, started, data[1000:], 1000).json()
    assert done["status"] == "uploaded"
    assert done["duration_s"] == 12.5

    stored = list((tmp_path / "uploads").rglob("original.mov"))
    assert [p.read_bytes() for p in stored] == [data]


def test_resume_after_page_closed(client: TestClient) -> None:
    data = fake_mp4(10)
    first = start(client, data).json()
    send(client, first, data[:500], 0)

    again = start(client, data).json()
    assert again["clip_id"] == first["clip_id"]
    assert again["offset"] == 500

    # The old token no longer works.
    assert send(client, first, data[500:], 500).status_code == 404
    assert send(client, again, data[500:], 500).json()["status"] == "uploaded"


def test_wrong_offset_says_where_to_continue(client: TestClient) -> None:
    data = fake_mp4(10)
    started = start(client, data).json()
    send(client, started, data[:300], 0)

    res = send(client, started, data[100:], 100)
    assert res.status_code == 409
    assert res.json()["detail"]["offset"] == 300

    status = client.get(
        f"/api/clips/{started['clip_id']}/upload",
        headers={"Authorization": f"Bearer {started['token']}"},
    ).json()
    assert status["offset"] == 300


def test_finished_upload_is_idempotent(client: TestClient) -> None:
    data = fake_mp4(10)
    started = start(client, data).json()
    send(client, started, data, 0)
    assert send(client, started, data, 0).json()["status"] == "uploaded"


@pytest.mark.parametrize(
    ("overrides", "limit"),
    [
        ({"consent": True, "consent_version": "old"}, "consent"),
        ({"filename": "clip.avi"}, "type"),
        ({"size": uploads.MAX_BYTES + 1}, "size"),
        ({"duration_s": 3}, "duration"),
        ({"duration_s": 301}, "duration"),
        ({"handle": "not a handle!"}, "handle"),
    ],
)
def test_rejections_name_the_limit(
    client: TestClient, overrides: dict, limit: str
) -> None:
    res = start(client, fake_mp4(10), **overrides)
    assert res.status_code == 422
    assert res.json()["detail"]["limit"] == limit
    assert res.json()["detail"]["message"]


def test_instagram_username_is_saved_and_email_is_optional(
    client: TestClient, tmp_path: Path
) -> None:
    data = fake_mp4(10)
    assert start(client, data).status_code == 201
    given = {
        "consent": True,
        "consent_version": uploads.CONSENT_VERSION,
        "email": "fan@example.com",
        "handle": "@dance.fan",
        "handle_platform": "instagram",
    }
    assert start(client, data, filename="b.mp4", **given).status_code == 201
    # A later upload updates the handle and keeps the optional email.
    assert start(client, data, filename="c.mp4").status_code == 201
    assert start(client, data, device_id=OTHER_FAN).status_code == 201

    conn = sqlite3.connect(tmp_path / "app.db")
    rows = {
        row[0]: row[1:]
        for row in conn.execute(
            "SELECT device_id, email, handle, consent_version FROM contributors"
        )
    }
    conn.close()
    assert rows == {
        FAN: ("fan@example.com", "festival_fan", uploads.CONSENT_VERSION),
        OTHER_FAN: (None, "festival_fan", uploads.CONSENT_VERSION),
    }


# The contributors table as the first version of this code made it.
OLD_CONTRIBUTORS = """
CREATE TABLE contributors (
    id               INTEGER PRIMARY KEY,
    event_id         INTEGER NOT NULL REFERENCES events(id),
    email            TEXT NOT NULL COLLATE NOCASE,
    handle           TEXT,
    handle_platform  TEXT,
    role             TEXT NOT NULL DEFAULT 'fan',
    consent_version  TEXT NOT NULL,
    consented_at     TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    UNIQUE (event_id, email)
);
"""


def test_old_database_is_upgraded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = sqlite3.connect(tmp_path / "app.db")
    conn.executescript(OLD_CONTRIBUTORS + db.SCHEMA)
    conn.executescript("""
        INSERT INTO events VALUES (1, 'Festival Main Stage', 'FestivalMainStage', 'open', 'x');
        INSERT INTO contributors VALUES (7, 1, 'old@example.com', NULL, NULL, 'fan', 'v1', 'x', 'x');
        INSERT INTO clips (id, contributor_id, original_name, size_bytes, storage_key,
                           status, token_hash, created_at, updated_at)
        VALUES ('c1', 7, 'a.mp4', 10, 'k', 'uploading', 'h', 'x', 'x');
    """)
    conn.commit()
    conn.close()

    monkeypatch.setenv("SETTOSOCIAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SETTOSOCIAL_FFMPEG", str(tmp_path / "no-ffmpeg.exe"))
    with TestClient(app) as client:
        assert start(client, fake_mp4(10)).status_code == 201

    conn = sqlite3.connect(tmp_path / "app.db")
    assert conn.execute(
        "SELECT id, email, consent_version, device_id FROM contributors WHERE id = 7"
    ).fetchone() == (7, "old@example.com", "v1", None)
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    conn.close()


def test_database_with_other_events_gets_the_demo_event(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = sqlite3.connect(tmp_path / "app.db")
    conn.executescript(db.SCHEMA)
    conn.execute(
        "INSERT INTO events (name, hashtag, created_at) VALUES ('Old', 'OldDemo', 'x')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setenv("SETTOSOCIAL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SETTOSOCIAL_FFMPEG", str(tmp_path / "no-ffmpeg.exe"))
    with TestClient(app) as client:
        res = client.get(f"/api/events/{EVENT}")
        assert res.status_code == 200
        assert res.json()["name"] == db.DEMO_EVENT[0]
    # Opening the app again doesn't add it twice.
    with TestClient(app):
        pass

    conn = sqlite3.connect(tmp_path / "app.db")
    assert conn.execute(
        "SELECT COUNT(*) FROM events WHERE hashtag = ?", (EVENT,)
    ).fetchone() == (1,)
    conn.close()


@pytest.mark.parametrize("device_id", [None, "", "short", "not/allowed-characters!"])
def test_device_id_is_required(client: TestClient, device_id: str | None) -> None:
    assert start(client, fake_mp4(10), device_id=device_id).status_code == 422


def test_server_checks_real_duration(client: TestClient) -> None:
    data = fake_mp4(3)
    started = start(client, data, duration_s=None).json()
    done = send(client, started, data, 0).json()
    assert done["status"] == "failed"
    assert "at least 5 seconds" in done["failure_reason"]


def test_server_rejects_non_video(client: TestClient) -> None:
    data = b"<html>definitely not a video</html>"
    started = start(client, data, filename="fake.mp4").json()
    done = send(client, started, data, 0).json()
    assert done["status"] == "failed"
    assert "MP4 or MOV" in done["failure_reason"]


def test_no_limit_on_clips_per_fan(client: TestClient) -> None:
    data = fake_mp4(10)
    for i in range(50):
        assert start(client, data, filename=f"clip{i}.mp4").status_code == 201


def test_wrong_token(client: TestClient) -> None:
    data = fake_mp4(10)
    started = start(client, data).json() | {"token": "guess"}
    assert send(client, started, data, 0).status_code == 404


@pytest.mark.parametrize("moov_last", [True, False])
@pytest.mark.parametrize("version", [0, 1])
def test_read_duration(tmp_path: Path, moov_last: bool, version: int) -> None:
    path = tmp_path / "v.mp4"
    path.write_bytes(fake_mp4(42.25, moov_last=moov_last, version=version))
    assert media.read_duration(path) == 42.25


def test_read_duration_truncated(tmp_path: Path) -> None:
    path = tmp_path / "v.mp4"
    path.write_bytes(fake_mp4(10)[:-20])
    with pytest.raises(media.NotAVideo):
        media.read_duration(path)


def test_upload_requires_consent_and_instagram_handle(client: TestClient) -> None:
    data = fake_mp4(10)
    assert start(client, data, handle=None).status_code == 422
    assert start(client, data, consent=False).status_code == 422


def test_upload_uses_confirmed_invite_identity(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from contextlib import closing

    from app.instagram_tokens import create_invite_token

    monkeypatch.setenv("INSTAGRAM_INVITE_SECRET", "test-invite-secret")
    token = create_invite_token("ig-1", "verified.fan", "test-invite-secret", 3600)
    data = fake_mp4(10)
    assert start(client, data, instagram_invite=token).status_code == 422
    assert start(client, data, instagram_invite=token + "x").status_code == 400
    assert (
        client.post("/api/instagram/invite/confirm", json={"token": token}).status_code
        == 200
    )
    assert (
        start(client, data, instagram_invite=token, handle="different.fan").status_code
        == 201
    )
    with closing(sqlite3.connect(tmp_path / "app.db")) as conn:
        assert conn.execute(
            "SELECT handle, instagram_igsid FROM contributors"
        ).fetchone() == (
            "verified.fan",
            "ig-1",
        )
