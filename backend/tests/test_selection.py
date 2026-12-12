"""Staff choosing the segments of a video: manual and mix mode share this backend."""

from contextlib import closing
from pathlib import Path
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from app import edit
from app.db import connect
from app.main import app
from app.pipeline.models import Candidate, EditPlan, Event, SyncedClip
from tests.test_admin import DASHBOARD, add_clip, fake_worker, request_video

SLOTS = 3


def planned(slots: int = SLOTS) -> dict:
    """What plan_video returns: three cameras for every slot of 2 s, c1 suggested."""
    candidates = []
    for slot in range(slots):
        for n, clip in enumerate(("c1", "c2", "c3")):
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
        "reference_clip": "c1",
        "moment": moment | {"score": 1.0, "contributors": []},
        "slots": slots,
        "candidates": candidates,
    }


@pytest.fixture
def review(staff: TestClient, monkeypatch: pytest.MonkeyPatch):
    """A video in 'review': (render id, candidate ids by slot)."""
    for clip, person in (("c1", 1), ("c2", 2), ("c3", 3)):
        add_clip(staff, clip, person)
    render_id = request_video_mode(staff, monkeypatch, "manual")
    assert fake_worker(plan_video=lambda *a: planned()).process_one() is True
    return render_id, ids(render_id)


def request_video_mode(staff: TestClient, monkeypatch, mode: str) -> int:
    with monkeypatch.context() as m:
        m.setattr(app.state.worker, "find_ffmpeg", lambda: "ffmpeg")
        m.setattr(app.state.worker, "notify", lambda: None)
        res = staff.post(f"{DASHBOARD}/renders", json={"mode": mode})
    assert res.status_code == 201
    return res.json()["id"]


def ids(render_id: int) -> list[dict[str, int]]:
    with closing(connect(app.state.db_path)) as conn:
        rows = conn.execute(
            "SELECT id, slot, clip_id FROM candidates WHERE render_id = ?", (render_id,)
        ).fetchall()
    out: list[dict[str, int]] = [{} for _ in range(SLOTS)]
    for r in rows:
        out[r["slot"]][r["clip_id"]] = r["id"]
    return out


def finish(staff: TestClient, render_id: int, body: dict | None = None):
    # Has ffmpeg as far as the API is concerned; the app's own worker is told nothing.
    with (
        mock.patch.object(app.state.worker, "find_ffmpeg", lambda: "ffmpeg"),
        mock.patch.object(app.state.worker, "notify", lambda: None),
    ):
        return staff.post(url(render_id, "finish"), json=body)


def url(render_id: int, what: str) -> str:
    return f"/api/admin/renders/{render_id}/{what}"


def decide(staff: TestClient, render_id: int, decisions: dict[int, str | None]):
    return staff.put(url(render_id, "selection"), json={"decisions": decisions})


def test_planning_stops_for_staff_and_keeps_the_candidates(
    staff: TestClient, review
) -> None:
    render_id, _ = review
    job = staff.get(DASHBOARD).json()["job"]
    assert (job["status"], job["mode"]) == ("review", "manual")

    data = staff.get(url(render_id, "review")).json()
    assert (data["needed"], data["kept"], data["seconds"]) == (SLOTS, 0, 6.0)
    assert data["automatic"] == [1, 2, 3] and data["problem"] is None
    first = data["slots"][1]
    assert (first["at"], first["length"]) == (2.0, 2.0)
    assert [c["clip_id"] for c in first["candidates"]] == ["c1", "c2", "c3"]
    assert (
        first["candidates"][0] | {"suggested": True, "from": "@ana"}
        == first["candidates"][0]
    )
    assert first["candidates"][1]["from"] == "Fan 2"
    assert first["candidates"][0]["clip_start"] == 3.0


def test_decisions_survive_a_reload(staff: TestClient, review) -> None:
    render_id, slots = review
    assert (
        decide(
            staff, render_id, {slots[0]["c2"]: "keep", slots[1]["c1"]: "reject"}
        ).status_code
        == 200
    )
    data = staff.get(url(render_id, "review")).json()
    decisions = {c["id"]: c["decision"] for s in data["slots"] for c in s["candidates"]}
    assert decisions[slots[0]["c2"]] == "keep" and decisions[slots[1]["c1"]] == "reject"
    assert data["kept"] == 1 and data["automatic"] == [2, 3]
    # a decision can be taken back
    decide(staff, render_id, {slots[0]["c2"]: None})
    data = staff.get(url(render_id, "review")).json()
    assert data["kept"] == 0


def test_only_one_segment_per_slot(staff: TestClient, review) -> None:
    render_id, slots = review
    assert decide(staff, render_id, {slots[0]["c1"]: "keep"}).status_code == 200
    res = decide(staff, render_id, {slots[0]["c2"]: "keep"})
    assert res.status_code == 422 and "Slot 1" in res.json()["detail"]["message"]
    # nothing of the refused change was saved
    data = staff.get(url(render_id, "review")).json()
    assert [c["decision"] for c in data["slots"][0]["candidates"]] == [
        "keep",
        None,
        None,
    ]
    # swapping in one request is fine
    res = decide(staff, render_id, {slots[0]["c1"]: None, slots[0]["c2"]: "keep"})
    assert res.status_code == 200


def test_ids_must_belong_to_the_video(
    staff: TestClient, review, monkeypatch: pytest.MonkeyPatch
) -> None:
    render_id, slots = review
    other = request_video_mode(staff, monkeypatch, "mix")  # replaces the first one
    assert staff.get(f"{DASHBOARD}").json()["job"]["id"] == other
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "UPDATE renders SET status = 'review', plan = '{}' WHERE id = ?", (other,)
        )
        conn.commit()
    res = decide(staff, other, {slots[0]["c1"]: "keep"})  # a segment of the first video
    assert res.status_code == 422
    assert decide(staff, other, {99999: "keep"}).status_code == 422
    res = finish(staff, other, {"decisions": {slots[0]["c1"]: "keep"}})
    assert res.status_code == 422
    # the first video was replaced, so it can't be changed any more
    assert decide(staff, render_id, {slots[0]["c1"]: "keep"}).status_code == 409
    assert staff.get(url(render_id, "review")).status_code == 409


def test_bad_values_are_refused(staff: TestClient, review) -> None:
    render_id, slots = review
    for body in (
        {"decisions": {slots[0]["c1"]: "maybe"}},
        {"decisions": {"x": "keep"}},
    ):
        assert staff.put(url(render_id, "selection"), json=body).status_code == 422


def test_needs_the_key_and_a_video_waiting_for_a_choice(
    staff: TestClient, review
) -> None:
    render_id, slots = review
    assert staff.get(url(999, "review")).status_code == 404
    assert decide(staff, 999, {}).status_code == 404
    staff.post("/api/admin/logout")
    assert staff.get(url(render_id, "review")).status_code == 401
    assert decide(staff, render_id, {slots[0]["c1"]: "keep"}).status_code == 401
    assert finish(staff, render_id).status_code == 401
    assert staff.post(url(render_id, "cancel")).status_code == 401
    with closing(connect(app.state.db_path)) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM candidates WHERE decision IS NOT NULL"
            ).fetchone()[0]
            == 0
        )


def test_an_automatic_video_has_nothing_to_choose(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    render_id = request_video(staff, monkeypatch).json()["id"]
    assert staff.get(url(render_id, "review")).status_code == 404
    assert finish(staff, render_id).status_code == 404


def test_finishing_renders_the_choice_and_fills_the_rest(
    staff: TestClient, review
) -> None:
    render_id, slots = review
    decide(staff, render_id, {slots[1]["c3"]: "keep", slots[2]["c1"]: "reject"})
    seen = {}

    def render_chosen(event, rows, storage, folder, stage, plan, picks, mode):
        seen.update(plan=plan, picks=picks, mode=mode, rows=[r["id"] for r in rows])
        stage("Rendering the video")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "video.mp4").write_bytes(b"chosen video")
        return {
            "caption": "chosen",
            "seconds": 6.0,
            "mood": "energetic",
            "segments": [
                {
                    "clip_id": p.clip_id,
                    "start": p.start - 10,
                    "end": p.end - 10,
                    "reasons": [],
                }
                for p in picks
            ],
        }

    res = finish(staff, render_id)
    assert res.status_code == 202 and res.json()["automatic"] == [1, 3]
    assert staff.get(DASHBOARD).json()["job"]["status"] == "queued"
    # a second click, or more decisions, can't change what was sent
    assert finish(staff, render_id).status_code == 409
    assert decide(staff, render_id, {slots[0]["c1"]: "keep"}).status_code == 409

    assert fake_worker(render_chosen=render_chosen).process_one() is True
    # kept c3; slot 1 got the suggested c1; slot 3 had c1 rejected, so the next best, c2
    assert [p.clip_id for p in seen["picks"]] == ["c1", "c3", "c2"]
    assert [(p.start, p.end) for p in seen["picks"]] == [(10, 12), (12, 14), (14, 16)]
    assert seen["mode"] == "manual" and seen["plan"]["reference_clip"] == "c1"
    data = staff.get(DASHBOARD).json()
    assert data["job"]["status"] == "done" and data["video"]["caption"] == "chosen"
    assert staff.get(f"/api/admin/renders/{render_id}/video").content == b"chosen video"


def test_finish_can_carry_the_decisions(staff: TestClient, review) -> None:
    render_id, slots = review
    body = {"decisions": {slots[k]["c2"]: "keep" for k in range(SLOTS)}}
    assert finish(staff, render_id, body).json()["automatic"] == []
    with closing(connect(app.state.db_path)) as conn:
        kept = conn.execute(
            "SELECT COUNT(*) FROM candidates WHERE decision = 'keep'"
        ).fetchone()[0]
    assert kept == SLOTS


def test_finish_refuses_two_kept_in_one_slot(staff: TestClient, review) -> None:
    render_id, slots = review
    body = {"decisions": {slots[0]["c1"]: "keep", slots[0]["c2"]: "keep"}}
    assert finish(staff, render_id, body).status_code == 422
    assert staff.get(DASHBOARD).json()["job"]["status"] == "review"


def test_finish_refuses_a_slot_with_nothing_left(staff: TestClient, review) -> None:
    render_id, slots = review
    decide(staff, render_id, {slots[1][c]: "reject" for c in ("c1", "c2", "c3")})
    data = staff.get(url(render_id, "review")).json()
    assert "slot 2" in data["problem"]
    res = finish(staff, render_id)
    assert res.status_code == 422 and "slot 2" in res.json()["detail"]["message"]
    assert staff.get(DASHBOARD).json()["job"]["status"] == "review"
    # taking one rejection back is enough
    decide(staff, render_id, {slots[1]["c2"]: None})
    assert finish(staff, render_id).status_code == 202


def test_choosing_nothing_means_the_automatic_edit(staff: TestClient, review) -> None:
    render_id, _ = review
    res = finish(staff, render_id)
    assert res.json()["automatic"] == [1, 2, 3]
    picks = []
    fake_worker(
        render_chosen=lambda *a: picks.extend(a[6]) or {"caption": "", "segments": []}
    ).process_one()
    assert [p.clip_id for p in picks] == ["c1"] * SLOTS and all(
        p.suggested for p in picks
    )


def test_cancel_and_a_new_request_drop_the_waiting_video(
    staff: TestClient, review, monkeypatch: pytest.MonkeyPatch
) -> None:
    render_id, _ = review
    assert staff.post(url(render_id, "cancel")).status_code == 200
    assert staff.get(DASHBOARD).json()["job"]["status"] == "cancelled"
    assert staff.post(url(render_id, "cancel")).status_code == 409
    assert request_video_mode(staff, monkeypatch, "mix") > render_id


def test_a_failed_render_is_reported(staff: TestClient, review) -> None:
    render_id, _ = review
    finish(staff, render_id)

    def broken(*args):
        raise edit.CannotMakeVideo("A chosen clip isn't available any more.")

    fake_worker(render_chosen=broken).process_one()
    job = staff.get(DASHBOARD).json()["job"]
    assert job["status"] == "failed" and "isn't available" in job["error"]


def test_planning_stores_the_plan_again_after_a_restart(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_clip(staff, "c1", 1)
    add_clip(staff, "c2", 2)
    add_clip(staff, "c3", 3)
    render_id = request_video_mode(staff, monkeypatch, "mix")
    worker = fake_worker(plan_video=lambda *a: planned())
    worker.process_one()
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "UPDATE renders SET status = 'queued', plan = NULL WHERE id = ?",
            (render_id,),
        )
        conn.commit()
    worker.process_one()
    assert len(ids(render_id)[0]) == 3
    with closing(connect(app.state.db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 9


def test_an_old_database_gets_the_new_columns(tmp_path: Path) -> None:
    from app import db

    path = tmp_path / "old.db"
    with closing(db.connect(path)) as conn:
        conn.executescript(
            """
            CREATE TABLE events (id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                hashtag TEXT NOT NULL UNIQUE COLLATE NOCASE,
                status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL);
            CREATE TABLE renders (id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_id INTEGER NOT NULL, status TEXT NOT NULL, stage TEXT, error TEXT,
                video_key TEXT, details TEXT, created_at TEXT NOT NULL, finished_at TEXT);
            INSERT INTO events VALUES (1, 'E', 'E', 'open', 'now');
            INSERT INTO renders (event_id, status, created_at) VALUES (1, 'done', 'now');
            """
        )
        conn.commit()
    db.init(path)
    with closing(db.connect(path)) as conn:
        row = conn.execute("SELECT * FROM renders").fetchone()
        assert (row["mode"], row["plan"]) == ("auto", None)
        conn.execute("SELECT * FROM candidates").fetchall()
    db.init(path)  # running it again changes nothing


def test_render_chosen_renders_the_picked_segments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clips = [
        SyncedClip(
            id=c,
            contributor=c,
            original=tmp_path / f"{c}.mp4",
            proxy=tmp_path / f"{c}.mp4",
            offset=0.0,
            duration=30.0,
        )
        for c in ("c1", "c2")
    ]
    event = Event(
        name="E", hashtag="#e", reference_audio=tmp_path / "ref.wav", clips=clips
    )
    (tmp_path / "ref.wav").write_bytes(b"x")
    rendered: list[EditPlan] = []
    monkeypatch.setattr(
        edit, "_prepare", lambda *a, **k: (event, "c1", tmp_path / "ref.wav")
    )
    monkeypatch.setattr(edit, "render", lambda e, plan, out: rendered.append(plan))

    def pick(slot, clip, drop=False):
        return Candidate(
            slot=slot, clip_id=clip, contributor=clip, start=10.0 + 2 * slot,
            end=12.0 + 2 * slot, score=0.5, is_drop=drop,
        )  # fmt: skip

    picks = [pick(0, "c1"), pick(1, "c1"), pick(2, "c2"), pick(3, "c1")]
    rows = [{"id": "c1", "person": 1}, {"id": "c2", "person": 2}]
    plan = {"reference_clip": "c1", "moment": planned()["moment"] | {"end": 18.0}}
    details = edit.render_chosen({}, rows, None, tmp_path, lambda s: None, plan, picks)

    # the two neighboring c1 slots became one segment
    assert [(s.clip_id, s.start, s.end) for s in rendered[0].segments] == [
        ("c1", 10.0, 14.0), ("c2", 14.0, 16.0), ("c1", 16.0, 18.0),
    ]  # fmt: skip
    assert details["segments"][0] == {
        "clip_id": "c1",
        "start": 0.0,
        "end": 4.0,
        "reasons": [],
    }
    assert details["mode"] == "manual" and details["seconds"] == 8.0

    with pytest.raises(edit.CannotMakeVideo, match="c9"):
        edit.render_chosen(
            {}, rows, None, tmp_path, lambda s: None, plan, [pick(0, "c9")]
        )


def fail_render(
    staff: TestClient, render_id: int, text: str = "Couldn't render."
) -> None:
    assert finish(staff, render_id).status_code == 202

    def broken(*args):
        raise edit.CannotMakeVideo(text)

    fake_worker(render_chosen=broken).process_one()
    assert staff.get(DASHBOARD).json()["job"]["status"] == "failed"


def test_a_failed_render_can_be_retried_with_the_choices_kept(
    staff: TestClient, review
) -> None:
    render_id, slots = review
    decide(staff, render_id, {slots[0]["c2"]: "keep", slots[1]["c1"]: "reject"})
    fail_render(staff, render_id)
    job = staff.get(DASHBOARD).json()["job"]
    assert job["can_retry"] is True and job["error"]

    assert staff.post(url(render_id, "retry")).status_code == 200
    job = staff.get(DASHBOARD).json()["job"]
    assert (job["status"], job["error"], job["can_retry"]) == ("review", None, False)
    with closing(connect(app.state.db_path)) as conn:
        assert conn.execute("SELECT finished_at FROM renders").fetchone()[0] is None
    data = staff.get(url(render_id, "review")).json()
    assert data["kept"] == 1 and data["automatic"] == [2, 3]
    assert data["slots"][1]["candidates"][0]["decision"] == "reject"

    picks = []

    def render_chosen(event, rows, storage, folder, stage, plan, picks_, mode):
        picks.extend(picks_)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "video.mp4").write_bytes(b"second try")
        return {"caption": "ok", "seconds": 6.0, "segments": []}

    assert finish(staff, render_id).status_code == 202
    fake_worker(render_chosen=render_chosen).process_one()
    assert picks[0].clip_id == "c2"
    data = staff.get(DASHBOARD).json()
    assert data["job"]["status"] == "done" and data["video"]["caption"] == "ok"


def test_a_permanent_failure_still_shows_its_error(staff: TestClient, review) -> None:
    render_id, _ = review
    fail_render(staff, render_id, "A chosen clip (c2) isn't available any more.")
    staff.post(url(render_id, "retry"))
    fail_render(staff, render_id, "A chosen clip (c2) isn't available any more.")
    job = staff.get(DASHBOARD).json()["job"]
    assert "c2" in job["error"] and job["can_retry"] is True


def test_retry_is_refused_when_it_does_not_apply(
    staff: TestClient, review, monkeypatch: pytest.MonkeyPatch
) -> None:
    render_id, _ = review
    # not failed: waiting for a choice, queued
    assert staff.post(url(render_id, "retry")).status_code == 409
    finish(staff, render_id)
    assert staff.post(url(render_id, "retry")).status_code == 409
    assert staff.post(url(999, "retry")).status_code == 404

    # planning itself failed: no plan
    fail_render_id = render_id
    with closing(connect(app.state.db_path)) as conn:
        conn.execute(
            "UPDATE renders SET status = 'failed', plan = NULL WHERE id = ?",
            (fail_render_id,),
        )
        conn.commit()
    assert staff.get(DASHBOARD).json()["job"]["can_retry"] is False
    res = staff.post(url(render_id, "retry"))
    assert (
        res.status_code == 409
        and "nothing to reopen" in res.json()["detail"]["message"]
    )

    # an automatic video has nothing to choose
    with closing(connect(app.state.db_path)) as conn:
        conn.execute("UPDATE renders SET mode = 'auto' WHERE id = ?", (render_id,))
        conn.commit()
    assert staff.post(url(render_id, "retry")).status_code == 404


def test_retry_is_refused_when_a_newer_video_exists(
    staff: TestClient, review, monkeypatch: pytest.MonkeyPatch
) -> None:
    render_id, _ = review
    fail_render(staff, render_id)
    newer = request_video_mode(staff, monkeypatch, "mix")
    assert staff.get(DASHBOARD).json()["job"]["can_retry"] is False
    res = staff.post(url(render_id, "retry"))
    assert res.status_code == 409 and "newer" in res.json()["detail"]["message"]
    with closing(connect(app.state.db_path)) as conn:
        status = conn.execute(
            "SELECT status FROM renders WHERE id = ?", (render_id,)
        ).fetchone()[0]
        newest = conn.execute(
            "SELECT status FROM renders WHERE id = ?", (newer,)
        ).fetchone()[0]
    assert (status, newest) == ("failed", "queued")


def test_retry_needs_the_key(staff: TestClient, review) -> None:
    render_id, _ = review
    fail_render(staff, render_id)
    staff.post("/api/admin/logout")
    assert staff.post(url(render_id, "retry")).status_code == 401
    with closing(connect(app.state.db_path)) as conn:
        assert conn.execute("SELECT status FROM renders").fetchone()[0] == "failed"
