"""The database as the queue between the API and the worker, and what the worker
prepares without being asked."""

import subprocess
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db, edit, prepare
from app.db import connect
from app.lock import lock_file
from app.main import app
from app.sync.report import reference_file
from app.worker import Worker
from tests.test_admin import (
    DASHBOARD,
    add_clip,
    fake_worker,
    new_draft,
    renders_as,
    segments_for,
)

BACKEND = Path(__file__).resolve().parent.parent
SYNC_STATUS = "/api/admin/sync/events/FestivalMainStage/status"


def sql(statement: str, *args) -> list:
    with closing(connect(app.state.db_path)) as conn:
        rows = conn.execute(statement, args).fetchall()
        conn.commit()
    return rows


def two_clips(client: TestClient, *, sound: bool = False) -> None:
    add_clip(client, "c1", 1)
    add_clip(client, "c2", 2)
    if sound:
        sql("UPDATE clips SET audio_key = 'a.wav'")


class Pipeline:
    """Stands in for sync and for planning, and counts how often each ran."""

    def __init__(self, drafts: int = 2, **worker) -> None:
        self.synced = self.drafted = 0
        self.drafts = drafts
        self.problem: Exception | None = None
        self.worker = fake_worker(
            run_sync=self.sync, plan_drafts=self.plan_drafts, **worker
        )

    def sync(self, root: Path, event_id: int, progress) -> None:
        self.synced += 1
        progress(1, 3)

    def plan_drafts(self, event, rows, storage, folder, stage, local) -> list[dict]:
        self.drafted += 1
        stage("Scoring the clips")
        if self.problem:
            raise self.problem
        return [segments_for("c1", "c2") for _ in range(self.drafts)]

    def work(self) -> None:
        for _ in range(20):
            if not self.worker.process_one():
                return
        raise AssertionError("the worker never settled")


def drafts(staff: TestClient) -> list[int]:
    return [d["id"] for d in staff.get(DASHBOARD).json()["drafts"]]


def test_drafts_are_prepared_without_being_asked(staff: TestClient) -> None:
    two_clips(staff, sound=True)
    data = staff.get(DASHBOARD).json()
    assert data["sync"]["state"] == data["preparation"]["state"] == "waiting"

    pipeline = Pipeline(drafts=3)
    assert pipeline.worker.process_one() is True  # sync first, as its own job
    assert (pipeline.synced, pipeline.drafted) == (1, 0)
    assert staff.get(SYNC_STATUS).json() == {
        "state": "done",
        "done": 1,
        "total": 3,
        "error": None,
        "has_reference": False,
    }
    pipeline.work()

    data = staff.get(DASHBOARD).json()
    assert (pipeline.synced, pipeline.drafted) == (1, 1)
    assert len(data["drafts"]) == 3 and data["preparation"]["state"] == "done"


def test_sync_progress_is_in_the_database(staff: TestClient) -> None:
    two_clips(staff, sound=True)
    seen = {}

    def run_sync(root, event_id, progress) -> None:
        progress(2, 3)
        fake_worker().beat()
        # Another process, here the API, sees it while sync runs.
        seen.update(staff.get(SYNC_STATUS).json())

    fake_worker(run_sync=run_sync).process_one()
    assert (seen["state"], seen["done"], seen["total"]) == ("running", 2, 3)


def test_it_waits_while_clips_are_arriving(staff: TestClient) -> None:
    two_clips(staff)
    pipeline = Pipeline()
    for status in ("compressing", "uploading"):
        add_clip(staff, status, 3)
        sql("UPDATE clips SET status = ? WHERE id = ?", status, status)
        app.state.storage.create(f"1/{status}/original.mp4")
        assert (
            prepare.arriving(
                connect(app.state.db_path), app.state.storage.root.parent, 1
            )
            is True
        )
        sql("DELETE FROM clips WHERE id = ?", status)

    add_clip(staff, "c3", 3)
    sql("UPDATE clips SET status = 'uploaded' WHERE id = 'c3'")
    pipeline.worker.compress_one = lambda *a: False
    pipeline.work()
    assert pipeline.drafted == 0


def test_a_given_up_upload_holds_nothing_back(
    staff: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    two_clips(staff)
    add_clip(staff, "c3", 3)
    sql("UPDATE clips SET status = 'uploading' WHERE id = 'c3'")
    app.state.storage.create("1/c3/original.mp4")
    monkeypatch.setattr(prepare, "UPLOAD_IDLE_S", -1)
    pipeline = Pipeline()
    pipeline.work()
    assert pipeline.drafted == 1


def test_it_waits_for_the_inputs_to_settle(staff: TestClient) -> None:
    two_clips(staff)
    pipeline = Pipeline(settle_s=60)
    assert pipeline.worker.process_one() is False
    pipeline.worker.settle_s = 0
    pipeline.work()
    assert pipeline.drafted == 1

    # Dragging a nudge: each click starts the wait again.
    pipeline.worker.settle_s = 0.3
    for ms in (10, 20, 30):
        sql("INSERT OR REPLACE INTO clip_nudges VALUES ('c1', ?, 'now')", ms)
        assert pipeline.worker.process_one() is False
    time.sleep(0.35)
    pipeline.work()
    assert pipeline.drafted == 2


def test_footage_recording_and_nudges_prepare_again(staff: TestClient) -> None:
    two_clips(staff, sound=True)
    pipeline = Pipeline()
    pipeline.work()
    pipeline.work()  # nothing changed
    assert (pipeline.synced, pipeline.drafted) == (1, 1)

    sql("INSERT INTO clip_nudges VALUES ('c1', 40, 'now')")
    pipeline.work()
    assert (pipeline.synced, pipeline.drafted) == (1, 2)  # sync doesn't use nudges

    recording = reference_file(app.state.storage.root.parent, 1)
    recording.parent.mkdir(parents=True, exist_ok=True)
    recording.write_bytes(b"board")
    pipeline.work()
    recording.unlink()
    pipeline.work()
    assert (pipeline.synced, pipeline.drafted) == (3, 4)

    add_clip(staff, "c3", 3)
    pipeline.work()
    assert (pipeline.synced, pipeline.drafted) == (4, 5)


def test_preparing_again_keeps_what_staff_touched(staff: TestClient) -> None:
    two_clips(staff)
    pipeline = Pipeline(drafts=2)
    pipeline.work()
    kept, untouched = drafts(staff)
    segment = sql("SELECT id FROM candidates WHERE render_id = ? LIMIT 1", kept)[0][0]
    staff.put(
        f"/api/admin/renders/{kept}/selection", json={"decisions": {segment: "keep"}}
    )
    # A decision taken back still counts: staff worked on it.
    staff.put(
        f"/api/admin/renders/{kept}/selection", json={"decisions": {segment: None}}
    )
    asked = new_draft()
    staff.post(f"/api/admin/renders/{asked}/finish")
    pipeline.worker.render_chosen = renders_as(b"v")
    pipeline.work()

    add_clip(staff, "c3", 3)
    pipeline.work()
    after = drafts(staff)
    assert kept in after and untouched not in after and len(after) == 3
    assert [v["id"] for v in staff.get(DASHBOARD).json()["videos"]] == [asked]
    orphans = sql(
        "SELECT * FROM candidates WHERE render_id NOT IN (SELECT id FROM renders)"
    )
    assert orphans == []


def test_a_discarded_draft_stays_away_until_something_changes(
    staff: TestClient,
) -> None:
    two_clips(staff)
    pipeline = Pipeline(drafts=1)
    pipeline.work()
    staff.post(f"/api/admin/renders/{drafts(staff)[0]}/cancel")
    pipeline.work()
    Pipeline(drafts=1).work()  # nor after the worker restarts
    assert drafts(staff) == [] and pipeline.drafted == 1

    add_clip(staff, "c3", 3)
    pipeline.work()
    assert len(drafts(staff)) == 1


def test_a_failed_preparation_is_not_repeated(staff: TestClient) -> None:
    two_clips(staff)
    pipeline = Pipeline(drafts=1)
    pipeline.work()
    old = drafts(staff)

    pipeline.problem = edit.CannotMakeVideo("No moment to cut yet.")
    add_clip(staff, "c3", 3)
    pipeline.work()
    pipeline.work()
    assert pipeline.drafted == 2
    data = staff.get(DASHBOARD).json()
    assert data["preparation"] == {
        "state": "failed",
        "stage": None,
        "error": "No moment to cut yet.",
    }
    assert drafts(staff) == old  # what there was is still there

    pipeline.problem = None
    add_clip(staff, "c4", 4)
    pipeline.work()
    assert staff.get(DASHBOARD).json()["preparation"]["state"] == "done"


def test_a_failed_sync_still_gets_drafts(staff: TestClient) -> None:
    two_clips(staff, sound=True)
    pipeline = Pipeline(drafts=1)

    def broken(root, event_id, progress) -> None:
        raise RuntimeError("clip x has no audio")

    pipeline.worker.run_sync = broken
    pipeline.work()
    data = staff.get(DASHBOARD).json()
    assert (data["sync"]["state"], data["sync"]["error"]) == (
        "failed",
        "clip x has no audio",
    )
    assert len(data["drafts"]) == 1


def test_a_render_goes_before_compressing_and_preparing(staff: TestClient) -> None:
    two_clips(staff)
    staff.post(f"/api/admin/renders/{new_draft()}/finish")
    add_clip(staff, "c3", 3)
    sql("UPDATE clips SET status = 'uploaded' WHERE id = 'c3'")
    order = []
    pipeline = Pipeline()
    pipeline.worker.compress_one = lambda *a: order.append("compress") or False

    def render_chosen(*args, **kwargs):
        order.append("render")
        return renders_as(b"v")(*args, **kwargs)

    pipeline.worker.render_chosen = render_chosen
    assert pipeline.worker.process_one() is True
    assert order == ["render"]


def test_a_restart_redoes_what_was_running(staff: TestClient) -> None:
    two_clips(staff)
    pipeline = Pipeline(drafts=1)
    pipeline.work()
    render_id = drafts(staff)[0]
    staff.post(f"/api/admin/renders/{render_id}/finish")
    sql("UPDATE renders SET status = 'running', stage = 'Rendering'")
    sql("UPDATE preparations SET status = 'running'")

    worker = Pipeline().worker
    worker.recover()

    assert sql("SELECT status, stage FROM renders")[0][:] == ("queued", None)
    assert sql("SELECT * FROM preparations") == []


def test_only_one_worker_per_data_directory(tmp_path: Path) -> None:
    held = lock_file(tmp_path / "worker.lock")
    assert held is not None
    assert lock_file(tmp_path / "worker.lock") is None

    # A second worker process gives up at once, and leaves the jobs alone.
    result = subprocess.run(
        [sys.executable, "-m", "app.worker"],
        cwd=BACKEND,
        env={**__import__("os").environ, "SETTOSOCIAL_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert result.returncode == 1 and "already running" in result.stderr
    assert not (tmp_path / "app.db").exists()

    held.close()
    again = lock_file(tmp_path / "worker.lock")
    assert again is not None
    again.close()


def test_the_worker_says_it_is_running_until_it_stops(client: TestClient) -> None:
    worker = Worker(app.state.db_path, app.state.storage, find_ffmpeg=lambda: None)
    stop = threading.Event()
    thread = threading.Thread(target=worker.serve, args=(stop,))
    thread.start()
    with closing(connect(app.state.db_path)) as conn:
        for _ in range(100):
            if db.worker_state(conn)[0]:
                break
            time.sleep(0.02)
        assert db.worker_state(conn) == (True, False)
        stop.set()
        thread.join(timeout=10)
        assert db.worker_state(conn) == (False, False)


def test_an_old_database_is_upgraded_in_place(tmp_path: Path) -> None:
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
            INSERT INTO renders (event_id, status, created_at)
                VALUES (1, 'done', 'now'), (1, 'queued', 'now'), (1, 'failed', 'now');
            """
        )
        conn.commit()

    db.init(path)
    db.init(path)  # running it again changes nothing

    with closing(db.connect(path)) as conn:
        rows = conn.execute("SELECT * FROM renders ORDER BY id").fetchall()
        assert [r["status"] for r in rows] == ["done", "cancelled", "cancelled"]
        assert (rows[0]["mode"], rows[0]["plan"], rows[0]["touched"]) == (
            "auto",
            None,
            0,
        )
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        for table in ("candidates", "preparations", "worker_heartbeat"):
            conn.execute(f"SELECT * FROM {table}").fetchall()


def test_upgrading_keeps_decisions_safe(client: TestClient) -> None:
    """A draft chosen before there was a `touched` column counts as touched."""
    two_clips(client)
    decided, undecided = new_draft(), new_draft()
    sql("UPDATE candidates SET decision = 'keep' WHERE render_id = ?", decided)
    sql("ALTER TABLE renders DROP COLUMN touched")

    db.init(app.state.db_path)

    touched = dict(sql("SELECT id, touched FROM renders"))
    assert touched == {decided: 1, undecided: 0}
