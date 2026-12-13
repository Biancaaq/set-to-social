import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from test_uploads import EVENT, mock_fan_identity  # noqa: F401

from app import db, wrapped
from app.acrcloud import parse_matches
from app.main import app
from app.storage import LocalStorage
from app.sync.report import reference_file, result_path
from app.wrapped_worker import WrappedWorker


def add_clip(conn, event, clip_id, uid, uploaded, duration=12):
    contributor = conn.execute(
        "INSERT INTO contributors (event_id, firebase_uid, created_at) VALUES (?, ?, ?)",
        (event, uid, db.now()),
    ).lastrowid
    conn.execute(
        """
        INSERT INTO clips (id, contributor_id, original_name, size_bytes, storage_key, duration_s,
            status, token_hash, audio_key, created_at, updated_at, uploaded_at, wrapped_consent)
        VALUES (?, ?, 'clip.mp4', 100, 'clip.mp4', ?, 'compressed', 'token', ?, ?, ?, ?, 1)
        """,
        (
            clip_id,
            contributor,
            duration,
            clip_id + ".wav",
            db.now(),
            db.now(),
            uploaded,
        ),
    )


def match():
    return {"start": 2, "end": 10, "artists": ["Artist"], "genres": ["Techno"]}


def test_rankings_use_latest_alignment_and_unique_accounts():
    rows = [
        {"id": clip, "firebase_uid": uid, "matches": json.dumps([match()])}
        for clip, uid in (("a", "fan1"), ("b", "fan1"), ("c", "fan2"))
    ]
    linked = {"a": ("group", 0, 1), "b": ("group", 4, 1)}
    assert wrapped.rankings(rows[:2], "artists", placements=linked) == [
        {"name": "Artist", "value": 12}
    ]
    assert wrapped.rankings(rows, "artists", festival=True) == [
        {"name": "Artist", "value": 2}
    ]


def test_schedule_worker_and_private_recap(staff, monkeypatch):
    end = "2040-06-02T03:00"
    response = staff.put(
        f"/api/admin/events/{EVENT}?view=wrapped",
        json={
            "ends_at": end,
            "timezone": "Europe/Bucharest",
        },
    )
    assert response.status_code == 200
    cutoff = int(
        datetime(2040, 6, 3, 12, tzinfo=ZoneInfo("Europe/Bucharest")).timestamp()
    )
    assert datetime.fromisoformat(response.json()["cutoff"]).timestamp() == cutoff

    class Provider:
        recorded = "1"
        linein = None
        region = "eu-west-1"
        submits = 0

        def submit(self, region, container, path):
            self.submits += 1
            return path.stem

        def result(self, region, container, remote_id):
            return [match()]

    provider = Provider()
    worker = WrappedWorker(app.state.db_path, app.state.storage, provider)
    now = int(time.time())
    with db.connect(app.state.db_path) as conn:
        event = conn.execute(
            "SELECT id FROM events WHERE hashtag = ?", (EVENT,)
        ).fetchone()["id"]
        add_clip(conn, event, "a", "test-fan", now - 5)
        add_clip(conn, event, "b", "test-fan", now - 5)
        add_clip(conn, event, "late", "test-fan", cutoff + 1)
        add_clip(conn, event, "old", "test-fan", now - 5)
        add_clip(conn, event, "private-failure", "other-fan", now - 5)
        conn.execute("UPDATE clips SET wrapped_consent = 0 WHERE id = 'old'")
        conn.execute("UPDATE clips SET status = 'failed' WHERE id = 'private-failure'")
    worker.tick()
    assert provider.submits == 3
    worker.tick()
    assert provider.submits == 3
    with db.connect(app.state.db_path) as conn:
        conn.execute("UPDATE music_scans SET due = 0 WHERE key != 'b'")
    worker.tick()
    endpoint = f"/api/events/me/clips?wrapped_event={EVENT}"
    response = staff.get(endpoint, headers={"Authorization": "Bearer test-fan"})
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["artists"] == [{"name": "Artist", "value": 16}]
    assert response.json()["pending"] == 1
    assert response.json()["upload_status"] == {
        "older": 1,
        "failed": 0,
        "incomplete": 0,
    }
    assert staff.get(endpoint).status_code == 401
    assert (
        staff.get(endpoint, headers={"Authorization": "Bearer other-fan"}).json()[
            "artists"
        ]
        == []
    )

    with db.connect(app.state.db_path) as conn:
        wrapped.publish(conn, cutoff, 5, 1, 0.5)
        assert conn.execute("SELECT snapshot FROM wrapped_events").fetchone()[0] is None
        wrapped.publish(conn, cutoff + 5, 5, 1, 0.5)
        snapshot = json.loads(
            conn.execute("SELECT snapshot FROM wrapped_events").fetchone()[0]
        )
        assert snapshot["artists"] == [{"name": "Artist", "value": 1}]
        assert snapshot["contributors"] == 1
        conn.execute("UPDATE music_scans SET due = 0 WHERE key = 'b'")
    worker.tick()
    response = staff.get(endpoint, headers={"Authorization": "Bearer test-fan"})
    assert response.json()["artists"] == [{"name": "Artist", "value": 24}]
    assert response.json()["festival"] == snapshot


def test_acrcloud_uses_file_offsets_and_filters_low_scores():
    song = {
        "title": "Track",
        "score": 90,
        "acrid": "123",
        "sample_begin_time_offset_ms": 2200,
    }
    assert parse_matches(
        [
            {"offset": 14, "played_duration": 5, "result": song},
            {"offset": 25, "played_duration": 3, "result": song | {"score": 50}},
        ],
        80,
    ) == [
        {
            "track_id": "123",
            "title": "Track",
            "start": 14,
            "end": 19,
            "score": 90,
            "artists": [],
            "genres": [],
        }
    ]


def test_staff_can_generate_highlights_without_a_schedule(staff, monkeypatch):
    endpoint = f"/api/admin/events/{EVENT}?view=wrapped"
    body = {"action": "generate_now"}
    assert staff.put(endpoint, json=body).status_code == 503
    monkeypatch.setattr(app.state, "wrapped_recognition", True)
    with db.connect(app.state.db_path) as conn:
        event = conn.execute(
            "SELECT id FROM events WHERE hashtag = ?", (EVENT,)
        ).fetchone()["id"]
        add_clip(conn, event, "pending", "test-fan", int(time.time()))

    response = staff.put(endpoint, json=body)
    assert response.status_code == 200
    assert response.json()["generating"]
    cutoff = response.json()["cutoff"]
    assert staff.put(endpoint, json=body).json()["cutoff"] == cutoff
    with db.connect(app.state.db_path) as conn:
        wrapped.publish(conn, cutoff, 5, 1, 0.5)
        assert conn.execute("SELECT snapshot FROM wrapped_events").fetchone()[0] is None
        conn.execute(
            "INSERT INTO wrapped_clips (clip_id, status, matches, completed_at) VALUES (?, ?, ?, ?)",
            ("pending", "matched", json.dumps([match()]), cutoff + 1),
        )
    with db.connect(app.state.db_path) as conn:
        wrapped.publish(conn, cutoff + 1, 5, 1, 0.5)
        snapshot = json.loads(
            conn.execute("SELECT snapshot FROM wrapped_events").fetchone()[0]
        )
        assert snapshot["artists"] == [{"name": "Artist", "value": 1}]
    assert staff.put(endpoint, json=body).json()["published"]


def test_unscheduled_event_shares_soundboard_scan_and_trims_matches(tmp_path):
    class Provider:
        recorded = "1"
        linein = "2"
        region = "eu-west-1"

        def __init__(self):
            self.submissions = []

        def submit(self, region, container, path):
            self.submissions.append((container, path))
            return "shared-scan"

        def result(self, region, container, remote_id):
            return [match() | {"start": 103, "end": 109}]

    path = tmp_path / "app.db"
    db.init(path)
    provider = Provider()
    worker = WrappedWorker(path, LocalStorage(tmp_path / "uploads"), provider)
    now = int(time.time())
    with db.connect(path) as conn:
        event = conn.execute("SELECT id FROM events").fetchone()["id"]
        add_clip(conn, event, "first", "test-fan", now - 5)
        add_clip(conn, event, "second", "other-fan", now - 5)
    reference = reference_file(tmp_path, event)
    reference.parent.mkdir()
    reference.write_bytes(b"fixture")
    report = result_path(tmp_path, event)
    report.parent.mkdir()
    report.write_text(
        json.dumps(
            {
                "mode": "soundboard",
                "groups": [
                    {
                        "id": 0,
                        "clips": [
                            {"id": "first", "offset": 100, "rate": 1},
                            {"id": "second", "offset": 105, "rate": 1},
                        ],
                    }
                ],
            }
        )
    )
    worker.tick()
    with db.connect(path) as conn:
        conn.execute("UPDATE music_scans SET due = 0")
    worker.tick()
    with db.connect(path) as conn:
        found = {
            row["id"]: json.loads(row["matches"])[0]
            for row in conn.execute(wrapped.ELIGIBLE, (event,))
        }
    assert provider.submissions == [("2", reference)]
    assert (found["first"]["start"], found["first"]["end"]) == (3, 9)
    assert (found["second"]["start"], found["second"]["end"]) == (0, 4)
