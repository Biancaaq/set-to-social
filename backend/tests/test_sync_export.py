import json
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.db import DEMO_EVENT
from app.pipeline.run import load_event
from app.sync.export import export_event
from app.sync.report import result_path

REF, OTHER = "aa" * 16, "bb" * 16
HASHTAG = DEMO_EVENT[1]  # the demo event every fresh database gets


def clip(cid: str, offset: float, rate: float = 1.0, confidence: float = 1.0) -> dict:
    return {
        "id": cid,
        "name": f"{cid[:2]}.mp4",
        "duration": 20.0,
        "offset": offset,
        "rate": rate,
        "confidence": confidence,
    }


@pytest.fixture
def synced(staff: TestClient, tmp_path: Path) -> Path:
    """Two synced clips in the database, their files and a sync result."""
    with closing(db.connect(tmp_path / "app.db")) as conn:
        conn.execute(
            "INSERT INTO contributors (id, event_id, device_id, handle, created_at)"
            " VALUES (7, 1, 'd', 'ana', 'now')"
        )
        for cid in (REF, OTHER):
            conn.execute(
                "INSERT INTO clips (id, contributor_id, original_name, size_bytes,"
                " storage_key, status, token_hash, preview_key, audio_key, duration_s,"
                " created_at, updated_at)"
                " VALUES (?, 7, 'x.mp4', 1, ?, 'compressed', 'h', ?, ?, 20, 'now', 'now')",
                (
                    cid,
                    f"1/{cid}/original.mp4",
                    f"1/{cid}/preview.mp4",
                    f"1/{cid}/audio.wav",
                ),
            )
        conn.commit()
    report = {
        "groups": [
            {
                "id": 0,
                "reference": REF,
                "duration": 40,
                "clips": [clip(OTHER, 0.0, 1.00002, 0.9), clip(REF, 12.5)],
            }
        ],
        "unsynced": [],
        "links": [],
        "conflicts": [],
    }
    path = result_path(tmp_path, 1)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(report), encoding="utf-8")
    return tmp_path


def test_export_moves_the_timeline_to_start_at_the_reference(synced: Path) -> None:
    client_nudge = db.connect(synced / "app.db")
    client_nudge.execute(
        "INSERT INTO clip_nudges (clip_id, nudge_ms, updated_at) VALUES (?, 90, 'now')",
        (OTHER,),
    )
    client_nudge.commit()
    client_nudge.close()

    event = load_event(export_event(synced, 1, 0))

    by_id = {c.id: c for c in event.clips}
    assert event.hashtag == HASHTAG
    assert by_id[REF].offset == 0  # the reference is time zero
    assert by_id[OTHER].offset == pytest.approx(
        -12.5
    )  # it started before the reference
    assert by_id[OTHER].rate == pytest.approx(1.00002)
    assert by_id[OTHER].nudge == pytest.approx(0.09)
    assert by_id[REF].nudge == 0
    assert by_id[OTHER].confidence == 0.9
    assert by_id[REF].handle == "ana"
    assert (
        event.reference_audio.resolve()
        == (synced / "uploads" / "1" / REF / "audio.wav").resolve()
    )
    assert (
        by_id[REF].original.resolve()
        == (synced / "uploads" / "1" / REF / "original.mp4").resolve()
    )
    assert (
        by_id[REF].proxy.resolve()
        == (synced / "uploads" / "1" / REF / "preview.mp4").resolve()
    )


def test_export_without_a_sync_result_says_so(
    staff: TestClient, tmp_path: Path
) -> None:
    response = staff.post(f"/api/admin/sync/events/{HASHTAG}/groups/0/export")

    assert response.status_code == 404
    assert "not been run" in response.json()["detail"]["message"]


def test_export_of_an_unknown_group_is_not_found(
    synced: Path, staff: TestClient
) -> None:
    response = staff.post(f"/api/admin/sync/events/{HASHTAG}/groups/5/export")

    assert response.status_code == 404


def test_the_export_route_returns_the_file_and_the_command(
    synced: Path, staff: TestClient
) -> None:
    response = staff.post(f"/api/admin/sync/events/{HASHTAG}/groups/0/export")

    body = response.json()
    assert response.status_code == 200
    assert Path(body["event_json"]).is_file()
    assert "app.pipeline.run" in body["command"]
