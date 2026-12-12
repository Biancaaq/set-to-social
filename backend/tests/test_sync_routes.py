import json
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.db import DEMO_EVENT
from app.sync import routes
from app.sync.report import result_path

CLIP_ID = "ab" * 16
HASHTAG = DEMO_EVENT[1]  # the demo event every fresh database gets


def add_clip(root: Path, preview: bytes | None) -> None:
    """A clip row, and optionally its compressed copy on disk."""
    with closing(db.connect(root / "app.db")) as conn:
        conn.execute(
            "INSERT INTO contributors (id, event_id, device_id, created_at)"
            " VALUES (1, 1, 'd', 'now')"
        )
        conn.execute(
            "INSERT INTO clips (id, contributor_id, original_name, size_bytes,"
            " storage_key, status, token_hash, preview_key, created_at, updated_at)"
            " VALUES (?, 1, 'a.mp4', 1, 'k', 'compressed', 'h', ?, 'now', 'now')",
            (CLIP_ID, f"1/{CLIP_ID}/preview.mp4" if preview is not None else None),
        )
        conn.commit()
    if preview is not None:
        path = root / "uploads" / "1" / CLIP_ID / "preview.mp4"
        path.parent.mkdir(parents=True)
        path.write_bytes(preview)


def wait_until_done(staff: TestClient) -> dict:
    for _ in range(100):
        state = staff.get(f"/api/admin/sync/events/{HASHTAG}/status").json()
        if not state["running"]:
            return state
        time.sleep(0.02)
    raise AssertionError("sync never finished")


def test_results_are_missing_until_sync_has_run(staff: TestClient) -> None:
    response = staff.get(f"/api/admin/sync/events/{HASHTAG}/results")

    assert response.status_code == 404


def test_unknown_event_is_not_found(staff: TestClient) -> None:
    assert staff.get("/api/admin/sync/events/Nope/results").status_code == 404
    assert staff.get("/api/admin/sync/events/Nope/status").status_code == 404
    assert staff.post("/api/admin/sync/events/Nope/run").status_code == 404


def test_saved_results_are_returned(staff: TestClient, tmp_path: Path) -> None:
    report = {"groups": [], "unsynced": [], "links": [], "conflicts": []}
    path = result_path(tmp_path, 1)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report), encoding="utf-8")

    response = staff.get(f"/api/admin/sync/events/{HASHTAG}/results")

    assert response.status_code == 200
    # Results saved before there was a soundboard mode are read as matched clip to clip.
    assert response.json() == {**report, "mode": "clips"}


def test_run_needs_ffmpeg(staff: TestClient) -> None:
    response = staff.post(f"/api/admin/sync/events/{HASHTAG}/run")

    assert response.status_code == 503
    assert "ffmpeg" in response.json()["detail"]["message"]


def test_run_reports_progress_and_finishes(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(root: Path, event_id: int, progress) -> dict:
        progress(3, 6)
        return {}

    monkeypatch.setattr(routes, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(routes, "run_event_sync", fake)

    started = staff.post(f"/api/admin/sync/events/{HASHTAG}/run")
    state = wait_until_done(staff)

    assert started.status_code == 202
    assert state == {
        "running": False,
        "done": 3,
        "total": 6,
        "error": None,
        "has_reference": False,
    }


def test_a_failed_run_says_why(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(root: Path, event_id: int, progress) -> dict:
        raise RuntimeError("clip x has no audio")

    monkeypatch.setattr(routes, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(routes, "run_event_sync", broken)

    staff.post(f"/api/admin/sync/events/{HASHTAG}/run")
    state = wait_until_done(staff)

    assert state["error"] == "clip x has no audio"


def test_a_second_run_is_refused_while_one_is_running(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading

    release = threading.Event()
    monkeypatch.setattr(routes, "find_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(
        routes,
        "run_event_sync",
        lambda root, event_id, progress: release.wait(5) and {},
    )

    first = staff.post(f"/api/admin/sync/events/{HASHTAG}/run")
    second = staff.post(f"/api/admin/sync/events/{HASHTAG}/run")
    release.set()
    wait_until_done(staff)

    assert (first.status_code, second.status_code) == (202, 409)


def test_preview_supports_seeking(staff: TestClient, tmp_path: Path) -> None:
    add_clip(tmp_path, preview=bytes(range(100)))

    whole = staff.get(f"/api/admin/sync/clips/{CLIP_ID}/preview")
    part = staff.get(
        f"/api/admin/sync/clips/{CLIP_ID}/preview", headers={"Range": "bytes=10-19"}
    )

    assert whole.status_code == 200
    assert whole.headers["content-type"] == "video/mp4"
    assert part.status_code == 206
    assert part.content == bytes(range(10, 20))


@pytest.mark.parametrize("clip_id", ["../../app.db", "nothex", "cd" * 16])
def test_preview_rejects_bad_or_unknown_ids(staff: TestClient, clip_id: str) -> None:
    assert staff.get(f"/api/admin/sync/clips/{clip_id}/preview").status_code == 404


def test_preview_of_a_clip_without_a_copy_is_not_found(
    staff: TestClient, tmp_path: Path
) -> None:
    add_clip(tmp_path, preview=None)

    assert staff.get(f"/api/admin/sync/clips/{CLIP_ID}/preview").status_code == 404


def test_a_nudge_is_saved_and_shown_with_the_results(
    staff: TestClient, tmp_path: Path
) -> None:
    add_clip(tmp_path, preview=None)
    report = {
        "groups": [
            {"id": 0, "reference": CLIP_ID, "duration": 9, "clips": [{"id": CLIP_ID}]}
        ],
        "unsynced": [],
        "links": [],
        "conflicts": [],
    }
    path = result_path(tmp_path, 1)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report), encoding="utf-8")

    saved = staff.put(f"/api/admin/sync/clips/{CLIP_ID}/nudge", json={"nudge_ms": -120})
    shown = staff.get(f"/api/admin/sync/events/{HASHTAG}/results").json()
    staff.put(f"/api/admin/sync/clips/{CLIP_ID}/nudge", json={"nudge_ms": 0})
    cleared = staff.get(f"/api/admin/sync/events/{HASHTAG}/results").json()

    assert saved.status_code == 200
    assert shown["groups"][0]["clips"][0]["nudge"] == pytest.approx(-0.12)
    assert cleared["groups"][0]["clips"][0]["nudge"] == 0


@pytest.mark.parametrize("ms", [201, -201])
def test_a_nudge_beyond_200_ms_is_refused(
    staff: TestClient, tmp_path: Path, ms: int
) -> None:
    add_clip(tmp_path, preview=None)

    response = staff.put(
        f"/api/admin/sync/clips/{CLIP_ID}/nudge", json={"nudge_ms": ms}
    )

    assert response.status_code == 422


def test_nudging_an_unknown_clip_is_not_found(staff: TestClient) -> None:
    response = staff.put(
        f"/api/admin/sync/clips/{'cd' * 16}/nudge", json={"nudge_ms": 5}
    )

    assert response.status_code == 404


def test_a_soundboard_recording_can_be_uploaded_and_removed(staff: TestClient) -> None:
    url = f"/api/admin/sync/events/{HASHTAG}"

    put = staff.put(f"{url}/reference", content=b"RIFF" + bytes(1000))
    after_put = staff.get(f"{url}/status").json()["has_reference"]
    delete = staff.delete(f"{url}/reference")
    after_delete = staff.get(f"{url}/status").json()["has_reference"]

    assert (put.status_code, delete.status_code) == (204, 204)
    assert (after_put, after_delete) == (True, False)


def test_an_empty_recording_is_refused(staff: TestClient) -> None:
    response = staff.put(f"/api/admin/sync/events/{HASHTAG}/reference", content=b"")

    assert response.status_code == 422
    assert (
        staff.get(f"/api/admin/sync/events/{HASHTAG}/status").json()["has_reference"]
        is False
    )
