from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import demo
from app.db import connect
from app.main import app
from app.sync import routes
from tests.test_admin import DASHBOARD, add_clip, fake_worker, request_video


@pytest.fixture
def quick(staff: TestClient, monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Demo mode with two clips, a pre-made video and no real waiting."""
    monkeypatch.setitem(staff.app.state._state, "local_demo", True)
    waits: list[float] = []
    monkeypatch.setattr(demo.time, "sleep", waits.append)

    def premade(event, storage):
        video = storage.path("premade.mp4")
        video.parent.mkdir(parents=True, exist_ok=True)
        video.write_bytes(b"the video")
        return video, {"segments": [], "caption": "c", "seconds": 24.0}

    monkeypatch.setattr(demo, "premade", premade)
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 1)
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE clips SET duration_s = 20")
        conn.commit()
    return waits


def test_automatic_waits_then_shows_the_premade_video(
    staff: TestClient, quick: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    render_id = request_video(staff, monkeypatch).json()["id"]
    assert fake_worker(use_demo=True).process_one()
    assert sum(quick) == 10
    assert staff.get(f"/api/admin/renders/{render_id}/video").content == b"the video"


def test_choice_offers_segments_without_a_shared_moment(
    staff: TestClient, quick: list[float], monkeypatch: pytest.MonkeyPatch
) -> None:
    with monkeypatch.context() as m:
        m.setattr(app.state.worker, "find_ffmpeg", lambda: "ffmpeg")
        m.setattr(app.state.worker, "notify", lambda: None)
        res = staff.post(f"{DASHBOARD}/renders", json={"mode": "manual"})
        render_id = res.json()["id"]
        # Ready at once: the worker has not run.
        assert quick == []  # nothing to wait for before choosing
        review = staff.get(f"/api/admin/renders/{render_id}/review").json()
        assert len(review["slots"]) == demo.SLOTS
        assert staff.post(f"/api/admin/renders/{render_id}/finish").status_code == 202
    assert fake_worker(use_demo=True).process_one()
    assert sum(quick) == 10
    assert staff.get(f"/api/admin/renders/{render_id}/video").content == b"the video"


def test_new_clips_are_synced_without_being_asked(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[int] = []
    monkeypatch.setattr(
        routes, "start_sync", lambda job, event_id: started.append(event_id) or True
    )
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    routes.sync_new_clips(app)
    assert started == []  # neither clip has sound
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE clips SET audio_key = 'a.wav'")
        conn.commit()
    routes.sync_new_clips(app)
    routes.sync_new_clips(app)
    assert started == [1]


def test_shows_an_existing_video_without_rendering(staff: TestClient) -> None:
    key = "1/renders/9/video.mp4"
    app.state.storage.create(key)
    app.state.storage.path(key).write_bytes(b"old video")
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "INSERT INTO renders (event_id, status, mode, video_key, details,"
            " created_at) VALUES (1, 'done', 'auto', ?, ?, 'now')",
            (key, '{"caption": "c #FestivalMainStage", "segments": []}'),
        )
        conn.commit()
    other = {"id": 2, "hashtag": "Other"}
    video, details = demo.premade(other, app.state.storage)
    assert video.read_bytes() == b"old video"
    assert details["caption"] == "c #Other"  # renamed for the event it is shown to
