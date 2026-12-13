"""The background worker: its own process, `python -m app.worker`, beside the API.

The database is the queue: the API only records what is wanted, and the worker takes one
job at a time, so work survives a restart of either, and a job caught halfway is simply
done again. In order: videos staff asked for, compressed copies of new uploads, then what
it prepares by itself (app.prepare).

Only one worker runs for a data directory: it holds a lock on worker.lock.
"""

import json
import logging
import subprocess
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from app import compress, db, edit, prepare
from app.acrcloud import Scanning
from app.db import connect, now
from app.lock import lock_file
from app.replay import recognize
from app.replay.build import NothingToBuild, build_replay
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.report import run_event_sync
from app.wrapped_worker import WrappedWorker

log = logging.getLogger(__name__)

POLL_S = 1.5
BEAT_S = 2
# An event is prepared once its inputs stayed the same this long, so a batch of uploads
# or a run of nudge clicks is prepared once.
SETTLE_S = 8


class Worker:
    def __init__(
        self,
        db_path: Path,
        storage: LocalStorage,
        find_ffmpeg=compress.find_ffmpeg,
        run: compress.Runner = subprocess.run,
        plan_drafts=edit.plan_drafts,
        render_chosen=edit.render_chosen,
        run_sync=run_event_sync,
        run_replay=build_replay,
        settle_s: float = SETTLE_S,
        local: bool = False,
    ) -> None:
        self.db_path = db_path
        # The data directory: run_sync finds the database and the files under it.
        self.root = db_path.parent
        self.storage = storage
        self.find_ffmpeg = find_ffmpeg
        self.run = run
        self.plan_drafts = plan_drafts
        self.render_chosen = render_chosen
        self.run_sync = run_sync
        self.run_replay = run_replay
        self.settle_s = settle_s
        self.local = local
        # Event -> (inputs, since when they have been these).
        self._seen: dict[int, tuple[dict, float]] = {}
        self._warned = False

    def recover(self) -> None:
        """Puts back what a worker that stopped was in the middle of. Only for the one
        holding the lock, so another one's jobs are never interrupted."""
        with closing(connect(self.db_path)) as conn:
            conn.execute(
                "UPDATE clips SET status = 'uploaded' WHERE status = 'compressing'"
            )
            conn.execute(
                "UPDATE renders SET status = 'queued', stage = NULL"
                " WHERE status = 'running'"
            )
            conn.execute("DELETE FROM preparations WHERE status = 'running'")
            conn.commit()

    def beat(self) -> None:
        with closing(connect(self.db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO worker_heartbeat (id, beat_at, has_ffmpeg)"
                " VALUES (1, ?, ?)",
                (int(time.time()), self.find_ffmpeg() is not None),
            )
            conn.commit()

    def serve(self, stop: threading.Event) -> None:
        """Works until `stop` is set."""
        self.recover()
        self.beat()

        # On its own thread, because one job can take many minutes.
        def heartbeat() -> None:
            while not stop.wait(BEAT_S):
                try:
                    self.beat()
                except Exception:
                    log.exception("Could not write the heartbeat")

        beating = threading.Thread(target=heartbeat, name="heartbeat", daemon=True)
        beating.start()
        try:
            while not stop.is_set():
                try:
                    busy = self.process_one()
                except Exception:
                    log.exception("The worker failed on a job")
                    busy = False
                if not busy:
                    stop.wait(POLL_S)
        finally:
            stop.set()
            beating.join(timeout=5)
            # So the staff screens say at once that nothing is running.
            with closing(connect(self.db_path)) as conn:
                conn.execute("DELETE FROM worker_heartbeat")
                conn.commit()

    def process_one(self) -> bool:
        """Does the next job. Returns False when there was nothing to do."""
        ffmpeg = self.find_ffmpeg()
        if ffmpeg is None:
            # Clips wait. ffmpeg is looked for again on every pass, so installing it is
            # enough: they're done within seconds, without a restart.
            if not self._warned:
                log.warning(
                    "ffmpeg not found: uploads will wait for their compressed copy. "
                    "Install ffmpeg or set SETTOSOCIAL_FFMPEG to its path. No restart "
                    "is needed."
                )
                self._warned = True
            return False
        if self._warned:
            log.warning("ffmpeg found at %s: making compressed copies.", ffmpeg)
            self._warned = False

        with closing(connect(self.db_path)) as conn:
            return (
                self.render_one(conn)
                or self.compress_one(conn, ffmpeg)
                or self.prepare_one(conn)
            )

    def compress_one(self, conn, ffmpeg: str) -> bool:
        """Makes the compressed copy of the oldest finished upload."""
        clip = conn.execute(
            "SELECT * FROM clips WHERE status = 'uploaded' ORDER BY updated_at LIMIT 1"
        ).fetchone()
        if clip is None:
            return False
        # Take the clip only if it's still waiting.
        taken = conn.execute(
            """
            UPDATE clips SET status = 'compressing', updated_at = ?
            WHERE id = ? AND status = 'uploaded'
            """,
            (now(), clip["id"]),
        ).rowcount
        conn.commit()
        if not taken:
            return True  # Another worker got it. Look for the next one.

        folder = clip["storage_key"].rsplit("/", 1)[0]
        preview_key, audio_key = f"{folder}/preview.mp4", f"{folder}/audio.wav"
        try:
            has_audio = compress.compress(
                ffmpeg,
                self.storage.path(clip["storage_key"]),
                self.storage.path(preview_key),
                self.storage.path(audio_key),
                run=self.run,
            )
        except (compress.CompressError, OSError, subprocess.TimeoutExpired) as e:
            # The original is kept and the rest of the event carries on (spec II-5).
            log.warning("Compressing clip %s failed: %s", clip["id"], e)
            conn.execute(
                """
                UPDATE clips SET status = 'failed', failure_reason = ?, updated_at = ?
                WHERE id = ?
                """,
                (f"Couldn't make the compressed copy: {e}", now(), clip["id"]),
            )
            conn.commit()
            return True

        # The next step, analysis, isn't built yet, so the clip waits here.
        conn.execute(
            """
            UPDATE clips SET status = 'compressed', preview_key = ?, audio_key = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (preview_key, audio_key if has_audio else None, now(), clip["id"]),
        )
        conn.commit()
        return True

    def render_one(self, conn) -> bool:
        """Makes the video staff asked for first. Returns False when none is waiting."""
        job = conn.execute(
            "SELECT * FROM renders WHERE status = 'queued' ORDER BY queued_at, id LIMIT 1"
        ).fetchone()
        if job is None:
            return False
        taken = conn.execute(
            "UPDATE renders SET status = 'running' WHERE id = ? AND status = 'queued'",
            (job["id"],),
        ).rowcount
        conn.commit()
        if not taken:
            return True

        def stage(text: str) -> None:
            conn.execute("UPDATE renders SET stage = ? WHERE id = ?", (text, job["id"]))
            conn.commit()

        key = f"{job['event_id']}/renders/{job['id']}/video.mp4"
        folder = self.storage.path(key).parent
        try:
            event = conn.execute(
                "SELECT * FROM events WHERE id = ?", (job["event_id"],)
            ).fetchone()
            rows = edit.ready_clips(conn, job["event_id"])
            details = self.render_selection(conn, job, event, rows, folder, stage)
        except Exception as e:  # staff must see why, whatever it was
            log.warning("Making video %s failed", job["id"], exc_info=True)
            message = (
                str(e)
                if isinstance(e, edit.CannotMakeVideo | edit.SelectionError)
                else f"Couldn't make the video: {e}"
            )
            conn.execute(
                """
                UPDATE renders SET status = 'failed', stage = NULL, error = ?,
                    finished_at = ?
                WHERE id = ?
                """,
                (message, now(), job["id"]),
            )
        else:
            conn.execute(
                """
                UPDATE renders SET status = 'done', stage = NULL, video_key = ?,
                    details = ?, finished_at = ?
                WHERE id = ?
                """,
                (key, json.dumps(details), now(), job["id"]),
            )
        conn.commit()
        return True

    def render_selection(self, conn, job, event, rows, folder, stage) -> dict:
        """Renders the segments staff chose (and the automatic pick for slots they left)."""
        candidates = conn.execute(
            "SELECT * FROM candidates WHERE render_id = ? ORDER BY slot, id",
            (job["id"],),
        ).fetchall()
        chosen, _ = edit.resolve(candidates)
        return self.render_chosen(
            event,
            rows,
            self.storage,
            folder,
            stage,
            json.loads(job["plan"]),
            [edit.candidate(r) for r in chosen],
            local=self.local,
        )

    def prepare_one(self, conn) -> bool:
        """Syncs one event, or makes its drafts, if its footage changed. Returns False
        when no event needs it."""
        for event in conn.execute("SELECT * FROM events ORDER BY id").fetchall():
            wanted = prepare.inputs(conn, self.root, event["id"], local=self.local)
            if not wanted or prepare.arriving(conn, self.root, event["id"]):
                self._seen.pop(event["id"], None)
                continue
            seen = self._seen.get(event["id"])
            if seen is None or seen[0] != wanted:
                seen = self._seen[event["id"]] = (wanted, time.monotonic())
            made = dict(
                conn.execute(
                    "SELECT step, inputs FROM preparations WHERE event_id = ?",
                    (event["id"],),
                ).fetchall()
            )
            due = [s for s in prepare.STEPS if s in wanted and made.get(s) != wanted[s]]
            if not due or time.monotonic() - seen[1] < self.settle_s:
                continue
            step = {"sync": self.sync, "drafts": self.draft, "replay": self.replay}[
                due[0]
            ]
            self.run_step(conn, event, due[0], wanted[due[0]], step)
            return True
        return False

    def run_step(self, conn, event, name: str, inputs: str, step: Callable) -> None:
        """Runs one step, keeping its progress and outcome in `preparations`."""
        key = (event["id"], name)
        conn.execute(
            "INSERT OR REPLACE INTO preparations"
            " (event_id, step, status, inputs, updated_at)"
            " VALUES (?, ?, 'running', ?, ?)",
            (*key, inputs, now()),
        )
        conn.commit()

        def report(**values) -> None:
            columns = ", ".join(f"{column} = ?" for column in values)
            conn.execute(
                f"UPDATE preparations SET {columns}, updated_at = ?"
                " WHERE event_id = ? AND step = ?",
                (*values.values(), now(), *key),
            )
            conn.commit()

        try:
            step(conn, event, report)
        except Exception as e:  # shown to staff, so keep it readable
            log.warning("The %s of #%s failed", name, event["hashtag"], exc_info=True)
            conn.rollback()
            report(status="failed", stage=None, error=str(e) or "See the worker log.")
        else:
            report(status="done", stage=None)

    def sync(self, conn, event, report) -> None:
        self.run_sync(
            self.root,
            event["id"],
            lambda done, total: report(done=done, total=total),
        )

    def replay(self, conn, event, report) -> None:
        """Names the songs of the event's footage that has no lineup yet."""
        report(stage="Naming the songs")
        try:
            self.run_replay(
                self.root,
                event["id"],
                recognize.from_env(),
                lambda done, total: report(done=done, total=total),
            )
        except NothingToBuild:
            pass  # sync placed no clips: there is no concert to show yet

    def draft(self, conn, event, report) -> None:
        """Replaces the drafts staff haven't touched with new ones."""
        planned = self.plan_drafts(
            event,
            edit.ready_clips(conn, event["id"]),
            self.storage,
            self.storage.path(f"{event['id']}/renders/prepare"),
            lambda text: report(stage=text),
            local=self.local,
        )
        # One short transaction, so staff touching a draft meanwhile is not undone.
        conn.execute("BEGIN IMMEDIATE")
        stale = (
            "SELECT id FROM renders"
            " WHERE event_id = ? AND status = 'review' AND touched = 0"
        )
        conn.execute(
            f"DELETE FROM candidates WHERE render_id IN ({stale})", (event["id"],)
        )
        conn.execute(f"DELETE FROM renders WHERE id IN ({stale})", (event["id"],))
        for plan in planned:
            add_draft(conn, event["id"], plan)
        conn.commit()


def add_draft(conn, event_id: int, planned: dict) -> int:
    """Stores one of plan_drafts' plans, waiting for staff (status 'review')."""
    plan = {
        k: planned[k]
        for k in ("reference_clip", "moment", "slots", "beats", "drops")
        if k in planned
    }
    render_id = conn.execute(
        "INSERT INTO renders (event_id, status, mode, plan, created_at)"
        " VALUES (?, 'review', 'manual', ?, ?)",
        (event_id, json.dumps(plan), now()),
    ).lastrowid
    conn.executemany(
        """
        INSERT INTO candidates (render_id, slot, clip_id, contributor, start_s, end_s,
            clip_start_s, clip_end_s, crop_x, transition, is_drop, score, reasons,
            suggested)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                render_id, c["slot"], c["clip_id"], c["contributor"], c["start"],
                c["end"], c["clip_start"], c["clip_end"], c["crop_x"],
                json.dumps(c["transition"]), int(c["is_drop"]), c["score"],
                json.dumps(c["reasons"]), int(c["suggested"]),
            )
            for c in planned["candidates"]
        ],
    )  # fmt: skip
    return render_id


def main(*, local: bool = False) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s"
    )
    root = data_dir()
    root.mkdir(parents=True, exist_ok=True)
    lock = lock_file(root / "worker.lock")
    if lock is None:
        log.error("Another worker is already running for %s.", root)
        return 1
    with lock:
        db.init(root / "app.db")
        log.info("Worker started for %s", root)
        worker = Worker(root / "app.db", LocalStorage(root / "uploads"), local=local)
        recognition = None
        if not local:
            try:
                if provider := Scanning.configured():
                    recognition = WrappedWorker(
                        worker.db_path, worker.storage, provider
                    )
                    recognition.start()
            except ValueError:
                log.error(
                    "Festival Wrapped settings are invalid. Recognition is disabled."
                )
        try:
            worker.serve(threading.Event())
        except KeyboardInterrupt:
            log.info("Worker stopped. An unfinished job starts again next time.")
        finally:
            if recognition:
                recognition.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
