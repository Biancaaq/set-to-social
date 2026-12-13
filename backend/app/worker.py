"""The one background worker the spec's demo uses for processing (section 7).

It takes finished uploads, then requested videos, from the database one at a time, so the database is the
queue: work survives a restart, and a clip caught halfway is simply done again.
"""

import json
import logging
import subprocess
import threading
from contextlib import closing
from pathlib import Path

from app import compress, edit
from app.db import connect, now
from app.storage import LocalStorage

log = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        db_path: Path,
        storage: LocalStorage,
        find_ffmpeg=compress.find_ffmpeg,
        run: compress.Runner = subprocess.run,
        make_video=edit.make_video,
        plan_video=edit.plan_video,
        render_chosen=edit.render_chosen,
        on_clip_ready=None,
    ) -> None:
        self.db_path = db_path
        self.storage = storage
        self.find_ffmpeg = find_ffmpeg
        self.run = run
        self.make_video = make_video
        self.plan_video = plan_video
        self.render_chosen = render_chosen
        # Called with the event's id when a clip's compressed copy is ready.
        self.on_clip_ready = on_clip_ready
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._warned = False

    def start(self) -> None:
        with closing(connect(self.db_path)) as conn:
            # A clip that was compressing when the server stopped starts again.
            conn.execute(
                "UPDATE clips SET status = 'uploaded' WHERE status = 'compressing'"
            )
            conn.execute(
                "UPDATE renders SET status = 'queued' WHERE status = 'running'"
            )
            conn.commit()
        self._thread = threading.Thread(target=self._loop, name="worker", daemon=True)
        self._thread.start()

    def notify(self) -> None:
        """Called when an upload finishes, so it's picked up without waiting."""
        self._wake.set()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                busy = self.process_one()
            except Exception:
                log.exception("The worker failed on a clip")
                busy = False
            if not busy:
                self._wake.wait(timeout=10)
                self._wake.clear()

    def process_one(self) -> bool:
        """Does the oldest waiting job: a compressed copy, else a video.

        Returns False when there was nothing to do.
        """
        ffmpeg = self.find_ffmpeg()
        if ffmpeg is None:
            # Clips wait. ffmpeg is looked for again on every pass, so installing it is
            # enough: they're done within about 10 s, without a restart.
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
            clip = conn.execute(
                "SELECT * FROM clips WHERE status = 'uploaded' ORDER BY updated_at LIMIT 1"
            ).fetchone()
            if clip is None:
                return self.render_one(conn)
            # Take the clip only if it's still waiting, so two API processes (say, an
            # old dev server left running) never compress the same clip.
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
            event_id = conn.execute(
                "SELECT event_id FROM contributors WHERE id = ?",
                (clip["contributor_id"],),
            ).fetchone()["event_id"]
        if self.on_clip_ready and has_audio:
            try:
                self.on_clip_ready(event_id)
            except Exception:
                log.exception("Scheduling the replay update failed")
        return True

    def render_one(self, conn) -> bool:
        """Makes the oldest requested video. Returns False when none is waiting."""
        job = conn.execute(
            "SELECT * FROM renders WHERE status = 'queued' ORDER BY id LIMIT 1"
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
            if job["mode"] == "auto":
                details = self.make_video(event, rows, self.storage, folder, stage)
            elif job["plan"] is None:
                self.save_plan(
                    conn,
                    job["id"],
                    self.plan_video(event, rows, self.storage, folder, stage),
                )
                return True
            else:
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

    def save_plan(self, conn, render_id: int, planned: dict) -> None:
        """Keeps the segments to choose from and waits for staff (status 'review').

        Done again from scratch if the server stopped halfway, so old rows are cleared.
        """
        conn.execute("DELETE FROM candidates WHERE render_id = ?", (render_id,))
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
        plan = {k: planned[k] for k in ("reference_clip", "moment", "slots")}
        conn.execute(
            "UPDATE renders SET status = 'review', stage = NULL, plan = ? WHERE id = ?",
            (json.dumps(plan), render_id),
        )
        conn.commit()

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
            job["mode"],
        )
