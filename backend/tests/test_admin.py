from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import edit
from app.db import connect
from app.main import app
from app.pipeline import sync
from app.worker import Worker

EVENT = "FestivalMainStage"
DASHBOARD = f"/api/admin/events/{EVENT}"


def add_clip(client: TestClient, clip_id: str, person: int) -> None:
    """A processed clip in the database, with its compressed copy on disk."""
    key = f"1/{clip_id}/preview.mp4"
    app.state.storage.create(key)
    app.state.storage.path(key).write_bytes(b"small copy")
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO contributors (id, event_id, device_id, handle, created_at)
            VALUES (?, 1, ?, ?, 'now')
            """,
            (person, f"device-{person}", "ana" if person == 1 else None),
        )
        conn.execute(
            """
            INSERT INTO clips (id, contributor_id, original_name, size_bytes, storage_key,
                status, token_hash, preview_key, created_at, updated_at)
            VALUES (?, ?, 'a.mp4', 10, ?, 'compressed', 'x', ?, 'now', 'now')
            """,
            (clip_id, person, f"1/{clip_id}/original.mp4", key),
        )
        conn.commit()


def fake_worker(make_video=None, **steps) -> Worker:
    """A worker with stand-ins for the pipeline: make_video, plan_video, render_chosen."""
    if make_video is not None:
        steps["make_video"] = make_video
    return Worker(
        app.state.db_path, app.state.storage, find_ffmpeg=lambda: "ffmpeg", **steps
    )


def request_video(staff: TestClient, monkeypatch: pytest.MonkeyPatch):
    # Has ffmpeg as far as the API is concerned; the app's own worker still has none.
    with monkeypatch.context() as m:
        m.setattr(app.state.worker, "find_ffmpeg", lambda: "ffmpeg")
        m.setattr(app.state.worker, "notify", lambda: None)
        return staff.post(f"{DASHBOARD}/renders")


def test_logout(staff: TestClient) -> None:
    assert staff.get(DASHBOARD).status_code == 200
    staff.post("/api/admin/logout")
    assert staff.get(DASHBOARD).status_code == 401


def test_lists_clips(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    data = staff.get(DASHBOARD).json()
    assert {c["from"] for c in data["clips"]} == {"@ana", "Fan 2"}
    assert data["video"] is None
    assert data["sync_available"] is True
    assert staff.get("/api/admin/clips/c1/preview").content == b"small copy"
    assert staff.get("/api/admin/clips/nope/preview").status_code == 404


def test_one_person_is_not_enough_once_synced(staff: TestClient, monkeypatch) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 1)
    res = request_video(staff, monkeypatch)
    assert res.status_code == 409
    assert "2 different people" in res.json()["detail"]["message"]


def test_one_persons_clips_are_enough_without_sync(
    staff: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(sync, "AVAILABLE", False)
    add_clip(staff, "c1", 1)
    assert request_video(staff, monkeypatch).status_code == 409
    add_clip(staff, "c2", 1)
    assert request_video(staff, monkeypatch).status_code == 201


def test_makes_a_video(staff: TestClient, monkeypatch) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    render_id = request_video(staff, monkeypatch).json()["id"]
    assert request_video(staff, monkeypatch).status_code == 409  # already queued

    def make_video(event, rows, storage, folder, stage):
        assert [r["id"] for r in rows] == ["c1", "c2"]
        stage("Rendering the video")
        folder.mkdir(parents=True)
        (folder / "video.mp4").write_bytes(b"final video")
        segment = {"clip_id": "c2", "start": 0.0, "end": 4.0, "reasons": []}
        return {"caption": "hi", "seconds": 4.0, "segments": [segment]}

    worker = fake_worker(make_video)
    assert worker.process_one() is True
    assert worker.process_one() is False

    data = staff.get(DASHBOARD).json()
    assert data["job"]["status"] == "done"
    assert data["video"]["caption"] == "hi"
    assert {c["id"]: c["used_seconds"] for c in data["clips"]} == {
        "c1": None,
        "c2": 4.0,
    }
    assert staff.get(f"/api/admin/renders/{render_id}/video").content == b"final video"
    res = staff.get(f"/api/admin/renders/{render_id}/video?download=true")
    assert "attachment" in res.headers["content-disposition"]


def test_failure_keeps_the_last_video(staff: TestClient, monkeypatch) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)

    def works(event, rows, storage, folder, stage):
        return {"caption": "first", "seconds": 1.0, "segments": []}

    def fails(event, rows, storage, folder, stage):
        raise edit.CannotMakeVideo("Not enough footage.")

    for make_video in (works, fails):
        request_video(staff, monkeypatch)
        fake_worker(make_video).process_one()

    data = staff.get(DASHBOARD).json()
    assert data["job"] == data["job"] | {
        "status": "failed",
        "error": "Not enough footage.",
    }
    assert data["video"]["caption"] == "first"


def test_events_with_the_newest_footage_come_first(staff: TestClient) -> None:
    with closing(connect(app.state.db_path)) as conn:
        for name in ("Older", "Newer", "Failed", "Empty"):
            event = conn.execute(
                "INSERT INTO events (name, hashtag, created_at) VALUES (?, ?, 'x')",
                (name, name),
            ).lastrowid
            person = conn.execute(
                "INSERT INTO contributors (event_id, device_id, created_at)"
                " VALUES (?, ?, 'x')",
                (event, name),
            ).lastrowid
            if name == "Empty":
                continue
            day = {"Older": "01", "Newer": "02", "Failed": "03"}[name]
            conn.execute(
                "INSERT INTO clips (id, contributor_id, original_name, size_bytes,"
                " storage_key, status, token_hash, created_at, updated_at)"
                " VALUES (?, ?, 'a.mp4', 1, 'k', ?, 't', ?, 'x')",
                (
                    name,
                    person,
                    "failed" if name == "Failed" else "compressed",
                    f"2026-01-{day}",
                ),
            )
        conn.commit()

    order = [e["hashtag"] for e in staff.get("/api/admin/events").json()]

    assert order == ["Newer", "Older", "Empty", "Failed", "FestivalMainStage"]


def test_all_uploads_spans_events_and_keeps_playback_private(
    client: TestClient, staff: TestClient
) -> None:
    listing = "/api/admin/events?view=uploads"
    add_clip(staff, "a" * 32, 1)
    add_clip(staff, "b" * 32, 2)
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "INSERT INTO events (id, name, hashtag, created_at) VALUES (9, 'Other show', 'OtherShow', 'now')"
        )
        conn.execute("UPDATE contributors SET event_id = 9 WHERE id = 2")
        conn.execute("UPDATE clips SET status = 'uploading' WHERE id = ?", ("b" * 32,))
        conn.commit()

    result = staff.get(listing)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "private, no-store"
    found = {row["id"]: row for row in result.json()["clips"]}
    assert {row["event_hashtag"] for row in found.values()} == {EVENT, "OtherShow"}
    assert found["b" * 32]["video_url"] is None
    own_path = found["a" * 32]["video_url"]
    assert staff.get(own_path, headers={"Range": "bytes=0-4"}).status_code == 206
    assert isinstance(staff.get("/api/admin/events").json(), list)

    staff.post("/api/admin/logout")
    assert client.get(listing).status_code == 401
    assert client.get(own_path).status_code == 401


def test_all_uploads_denies_signed_in_viewer(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from app import staff_auth

    monkeypatch.setenv("SETTOSOCIAL_OWNER_EMAILS", "")
    monkeypatch.setattr(
        staff_auth,
        "verify_firebase",
        lambda _: staff_auth.Identity(
            "viewer", "viewer@example.com", int(time.time()) + 600
        ),
    )
    assert (
        client.post(
            "/api/admin/session", headers={"Authorization": "Bearer viewer"}
        ).status_code
        == 200
    )
    assert client.get("/api/admin/events?view=uploads").status_code == 403
    assert (
        client.get(
            "/api/admin/clips/" + ("a" * 32) + "/preview?source=playback"
        ).status_code
        == 403
    )
