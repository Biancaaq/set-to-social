"""The one background worker the spec's demo uses for processing (section 7).

It takes finished uploads from the database one at a time, so the database is the
queue: work survives a restart, and a clip caught halfway is simply done again.
"""

import logging
import subprocess
import threading
from contextlib import closing
from pathlib import Path

from app import compress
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
    ) -> None:
        self.db_path = db_path
        self.storage = storage
        self.find_ffmpeg = find_ffmpeg
        self.run = run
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
        """Compresses the oldest waiting clip. Returns False when there was nothing to do."""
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
                return False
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
        return True
