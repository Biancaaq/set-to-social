from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import edit
from app.db import connect
from app.main import app
from app.pipeline import sync
from app.worker import Worker, add_draft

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


def fake_worker(**steps) -> Worker:
    """A worker that doesn't wait, with stand-ins for the pipeline."""
    return Worker(
        app.state.db_path,
        app.state.storage,
        find_ffmpeg=lambda: "ffmpeg",
        **{"settle_s": 0} | steps,
    )


def segments_for(*clips: str, slots: int = 3) -> dict:
    """What plan_drafts returns for one moment: every clip for each slot of 2 s, the
    first one suggested."""
    candidates = []
    for slot in range(slots):
        for n, clip in enumerate(clips):
            candidates.append(
                {
                    "slot": slot,
                    "clip_id": clip,
                    "contributor": clip,
                    "start": 10.0 + 2 * slot,
                    "end": 12.0 + 2 * slot,
                    "crop_x": 0.5,
                    "transition": {"kind": "cut", "duration": 0.0},
                    "is_drop": False,
                    "score": 0.9 - 0.1 * n,
                    "reasons": [f"{clip} is steady"],
                    "suggested": n == 0,
                    "clip_start": 1.0 + 2 * slot,
                    "clip_end": 3.0 + 2 * slot,
                }
            )
    moment = {"start": 10.0, "end": 10.0 + 2 * slots, "mood": "energetic"}
    return {
        "reference_clip": clips[0],
        "moment": moment | {"score": 1.0, "contributors": []},
        "slots": slots,
        "candidates": candidates,
    }


def new_draft(*clips: str) -> int:
    with closing(connect(app.state.db_path)) as conn:
        render_id = add_draft(conn, 1, segments_for(*(clips or ("c1", "c2"))))
        conn.commit()
    return render_id


def renders_as(video: bytes, caption: str = "hi", **segment):
    """Stands in for render_chosen."""

    def render_chosen(event, rows, storage, folder, stage, plan, picks, local):
        stage("Rendering the video")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "video.mp4").write_bytes(video)
        segments = [{"start": 0.0, "end": 4.0, "reasons": [], **segment}]
        return {
            "caption": caption,
            "seconds": 4.0,
            "segments": segments if segment else [],
        }

    return render_chosen


def test_logout(staff: TestClient) -> None:
    assert staff.get(DASHBOARD).status_code == 200
    staff.post("/api/admin/logout")
    assert staff.get(DASHBOARD).status_code == 401


def test_lists_clips(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    data = staff.get(DASHBOARD).json()
    assert {c["from"] for c in data["clips"]} == {"@ana", "Fan 2"}
    assert data["videos"] == data["drafts"] == data["jobs"] == []
    assert data["worker"] == {"running": False}
    assert data["sync_available"] is True
    assert staff.get("/api/admin/clips/c1/preview").content == b"small copy"
    assert staff.get("/api/admin/clips/nope/preview").status_code == 404


def test_the_dashboard_says_whether_a_worker_is_running(staff: TestClient) -> None:
    fake_worker().beat()
    assert staff.get(DASHBOARD).json()["worker"] == {"running": True}
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE worker_heartbeat SET beat_at = beat_at - 60")
        conn.commit()
    assert staff.get(DASHBOARD).json()["worker"] == {"running": False}


def test_a_worker_without_ffmpeg_blocks_videos(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    render_id = new_draft()
    worker = fake_worker()
    worker.find_ffmpeg = lambda: None
    worker.beat()
    assert "ffmpeg" in staff.get(DASHBOARD).json()["blocked"]
    res = staff.post(f"/api/admin/renders/{render_id}/finish")
    assert res.status_code == 409 and "ffmpeg" in res.json()["detail"]["message"]


def test_one_person_is_not_enough_once_synced(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 1)
    assert "2 different people" in staff.get(DASHBOARD).json()["blocked"]
    assert fake_worker(plan_drafts=pytest.fail).process_one() is False


def test_one_persons_clips_are_enough_without_sync(
    staff: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(sync, "AVAILABLE", False)
    add_clip(staff, "c1", 1)
    assert staff.get(DASHBOARD).json()["blocked"] is not None
    add_clip(staff, "c2", 1)
    assert staff.get(DASHBOARD).json()["blocked"] is None


def test_several_drafts_and_videos_at_once(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    first, second, third = new_draft(), new_draft(), new_draft()
    # Asked for in this order, so made in this order.
    for render_id in (second, first):
        assert staff.post(f"/api/admin/renders/{render_id}/finish").status_code == 202
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE renders SET queued_at = '1' WHERE id = ?", (second,))
        conn.commit()

    data = staff.get(DASHBOARD).json()
    assert [j["status"] for j in data["jobs"]] == ["queued", "queued"]
    assert [d["id"] for d in data["drafts"]] == [third]

    worker = fake_worker(
        render_chosen=renders_as(b"one", "one", clip_id="c2"),
        plan_drafts=lambda *a, **k: [],
    )
    assert worker.process_one() is True
    assert [v["id"] for v in staff.get(DASHBOARD).json()["videos"]] == [second]
    worker.render_chosen = renders_as(b"two", "two", clip_id="c1")
    assert worker.process_one() is True

    data = staff.get(DASHBOARD).json()
    assert data["jobs"] == [] and {v["id"] for v in data["videos"]} == {first, second}
    assert staff.get(f"/api/admin/renders/{second}/video").content == b"one"
    assert staff.get(f"/api/admin/renders/{first}/video").content == b"two"
    res = staff.get(f"/api/admin/renders/{first}/video?download=true")
    assert "attachment" in res.headers["content-disposition"]
    # Which clips are used is read from the newest video.
    newest = data["videos"][0]["segments"][0]["clip_id"]
    used = {c["id"]: c["used_seconds"] for c in data["clips"]}
    assert used == {"c1": None, "c2": None} | {newest: 4.0}


def test_failure_keeps_the_other_videos(staff: TestClient) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)

    def fails(*args, **kwargs):
        raise edit.CannotMakeVideo("Not enough footage.")

    for render_chosen in (renders_as(b"ok", "first"), fails):
        staff.post(f"/api/admin/renders/{new_draft()}/finish")
        fake_worker(render_chosen=render_chosen).process_one()

    data = staff.get(DASHBOARD).json()
    assert data["jobs"][0] == data["jobs"][0] | {
        "status": "failed",
        "error": "Not enough footage.",
    }
    assert [v["caption"] for v in data["videos"]] == ["first"]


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
