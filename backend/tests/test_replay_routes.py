import json
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.db import DEMO_EVENT
from app.replay import recognize, segments
from app.replay.recognize import Match
from app.sync.report import result_path

HASHTAG = DEMO_EVENT[1]
CLIPS = ["a1" * 16, "b2" * 16, "c3" * 16]


def seed(root: Path, *, withdrawn: str | None = None) -> None:
    """Three cameras in two groups, with a sync result saved for them."""
    with closing(db.connect(root / "app.db")) as conn:
        conn.execute(
            "INSERT INTO contributors (id, event_id, device_id, handle, created_at)"
            " VALUES (1, 1, 'd', 'ana', 'now')"
        )
        for n, clip in enumerate(CLIPS):
            conn.execute(
                "INSERT INTO clips (id, contributor_id, original_name, size_bytes,"
                " storage_key, status, token_hash, preview_key, audio_key, created_at,"
                " updated_at) VALUES (?, 1, 'a.mp4', 1, 'k', ?, 'h', ?, ?, 'now', 'now')",
                (
                    clip,
                    "withdrawn" if clip == withdrawn else "synced",
                    f"1/{clip}/preview.mp4",
                    f"1/{clip}/audio.m4a",
                ),
            )
            path = root / "uploads" / "1" / clip / "preview.mp4"
            path.parent.mkdir(parents=True)
            path.write_bytes(b"video" * (n + 1))
        conn.commit()

    def clip(i: int, offset: float) -> dict:
        return {
            "id": CLIPS[i],
            "name": "a.mp4",
            "duration": 100.0,
            "offset": offset,
            "rate": 1.0,
            "confidence": 0.9,
        }

    report = {
        "mode": "clips",
        "groups": [
            # The second group was filmed first, so it plays first.
            {
                "id": 0,
                "reference": CLIPS[0],
                "started_at": 2000.0,
                "duration": 140.0,
                "clips": [clip(0, 0.0), clip(1, 40.0)],
            },
            {
                "id": 1,
                "reference": CLIPS[2],
                "started_at": 1000.0,
                "duration": 100.0,
                "clips": [clip(2, 0.0)],
            },
        ],
        "unsynced": [],
        "links": [],
        "conflicts": [],
    }
    path = result_path(root, 1)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report), encoding="utf-8")


class ByGroup:
    """Recognizer: the first group is band A's song, the second band B's."""

    def recognize(self, wav: bytes) -> Match | None:
        return Match("Band A", "One") if wav == b"g0" else Match("Band B", "Two")


def build(staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(recognize, "from_env", lambda: ByGroup())
    # The sound of clip c3 (group 1) says "g1"; the others say "g0".
    monkeypatch.setattr(
        segments,
        "snippet",
        lambda path, start, seconds=0: b"g1" if "c3" in str(path) else b"g0",
    )
    assert staff.post(f"/api/admin/replay/events/{HASHTAG}/build").status_code == 202
    for _ in range(200):
        state = staff.get(f"/api/admin/replay/events/{HASHTAG}").json()
        if not state["job"]["running"]:
            return
    raise AssertionError("never finished")


def test_nothing_is_public_until_staff_publishes(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    build(staff, tmp_path, monkeypatch)

    assert staff.get("/api/replay/events").json() == []
    assert staff.get(f"/api/replay/events/{HASHTAG}").status_code == 404
    assert staff.get(f"/api/replay/clips/{CLIPS[0]}/video").status_code == 404


def test_published_concert_is_in_playing_order_with_a_dashboard(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    build(staff, tmp_path, monkeypatch)
    res = staff.put(
        f"/api/admin/replay/events/{HASHTAG}/published", json={"published": True}
    )
    assert res.status_code == 204

    concert = staff.get(f"/api/replay/events/{HASHTAG}").json()

    assert [g["id"] for g in concert["groups"]] == [1, 0]  # earliest footage first
    assert [(s["artist"], s["title"]) for s in concert["segments"]] == [
        ("Band B", "Two"),
        ("Band A", "One"),
    ]
    assert [a["name"] for a in concert["artists"]] == ["Band B", "Band A"]
    cameras = concert["groups"][1]["clips"]
    assert [(c["camera"], c["credit"]) for c in cameras] == [(1, "ana"), (2, "ana")]
    listed = staff.get("/api/replay/events").json()
    assert listed[0]["hashtag"] == HASHTAG
    assert (listed[0]["songs"], listed[0]["cameras"]) == (2, 3)


def test_video_is_served_with_ranges_and_only_for_clips_still_there(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    build(staff, tmp_path, monkeypatch)
    staff.put(f"/api/admin/replay/events/{HASHTAG}/published", json={"published": True})

    video = staff.get(
        f"/api/replay/clips/{CLIPS[0]}/video", headers={"Range": "bytes=0-2"}
    )
    assert video.status_code == 206 and video.content == b"vid"

    with closing(db.connect(tmp_path / "app.db")) as conn:
        conn.execute("UPDATE clips SET status = 'withdrawn' WHERE id = ?", (CLIPS[0],))
        conn.commit()
    assert staff.get(f"/api/replay/clips/{CLIPS[0]}/video").status_code == 404
    concert = staff.get(f"/api/replay/events/{HASHTAG}").json()
    ids = [c["id"] for g in concert["groups"] for c in g["clips"]]
    assert CLIPS[0] not in ids


def test_cannot_publish_an_empty_replay(staff: TestClient) -> None:
    res = staff.put(
        f"/api/admin/replay/events/{HASHTAG}/published", json={"published": True}
    )

    assert res.status_code == 409


def test_build_needs_a_sync_result(staff: TestClient) -> None:
    res = staff.post(f"/api/admin/replay/events/{HASHTAG}/build")

    assert res.status_code == 409


def test_without_a_token_the_lineup_is_left_for_staff_to_name(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    monkeypatch.delenv("SETTOSOCIAL_ACRCLOUD_HOST", raising=False)
    assert staff.post(f"/api/admin/replay/events/{HASHTAG}/build").status_code == 202
    for _ in range(200):
        state = staff.get(f"/api/admin/replay/events/{HASHTAG}").json()
        if not state["job"]["running"]:
            break

    assert state["can_recognize"] is False
    assert [s["source"] for s in state["segments"]] == ["unknown", "unknown"]


def test_staff_names_a_song_and_a_rebuild_keeps_it(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    build(staff, tmp_path, monkeypatch)
    first = staff.get(f"/api/admin/replay/events/{HASHTAG}").json()["segments"][0]

    res = staff.put(
        f"/api/admin/replay/segments/{first['id']}",
        json={
            "group": first["group"],
            "start": first["start"],
            "end": first["end"],
            "artist": "  Headliner ",
            "title": "Encore",
        },
    )
    assert res.status_code == 204
    build(staff, tmp_path, monkeypatch)

    segments_ = staff.get(f"/api/admin/replay/events/{HASHTAG}").json()["segments"]
    mine = [s for s in segments_ if s["source"] == "staff"]
    assert [(s["artist"], s["title"]) for s in mine] == [("Headliner", "Encore")]
    # That group was left alone: no second song was added next to it.
    assert len([s for s in segments_ if s["group"] == first["group"]]) == 1


def test_staff_adds_and_deletes_a_song(staff: TestClient, tmp_path: Path) -> None:
    seed(tmp_path)

    made = staff.post(
        f"/api/admin/replay/events/{HASHTAG}/segments",
        json={"group": 0, "start": 0, "end": 50, "artist": "Band C", "title": "Hit"},
    )
    assert made.status_code == 201
    wrong = staff.post(
        f"/api/admin/replay/events/{HASHTAG}/segments",
        json={"group": 9, "start": 0, "end": 50},
    )
    backwards = staff.post(
        f"/api/admin/replay/events/{HASHTAG}/segments",
        json={"group": 0, "start": 60, "end": 50},
    )
    assert wrong.status_code == 422 and backwards.status_code == 422

    staff.delete(f"/api/admin/replay/segments/{made.json()['id']}")
    state = staff.get(f"/api/admin/replay/events/{HASHTAG}").json()
    assert state["segments"] == []


def test_replay_staff_routes_need_a_staff_session(client: TestClient) -> None:
    assert client.get(f"/api/admin/replay/events/{HASHTAG}").status_code == 401
    assert (
        client.put(
            f"/api/admin/replay/events/{HASHTAG}/published", json={"published": True}
        ).status_code
        == 401
    )


def test_a_song_filmed_by_one_phone_is_in_the_replay(
    staff: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(tmp_path)
    path = result_path(tmp_path, 1)
    report = json.loads(path.read_text(encoding="utf-8"))
    # Sync found nothing to match the third clip with: it is a group of one.
    lone = report["groups"].pop(1)["clips"][0]
    report["unsynced"] = [
        {
            "id": lone["id"],
            "name": "a.mp4",
            "duration": lone["duration"],
            "reason": "no other clip overlaps it",
            "alone": True,
            "started_at": 1000.0,
        }
    ]
    path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(recognize, "from_env", lambda: ByGroup())
    monkeypatch.setattr(segments, "snippet", lambda path, start, seconds=0: b"g1")
    assert staff.post(f"/api/admin/replay/events/{HASHTAG}/build").status_code == 202
    for _ in range(200):
        if not staff.get(f"/api/admin/replay/events/{HASHTAG}").json()["job"][
            "running"
        ]:
            break
    staff.put(f"/api/admin/replay/events/{HASHTAG}/published", json={"published": True})

    concert = staff.get(f"/api/replay/events/{HASHTAG}").json()

    assert [len(g["clips"]) for g in concert["groups"]] == [1, 2]
    assert {s["title"] for s in concert["segments"]} == {"Two"}
