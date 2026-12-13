"""Polls durable recognition jobs without blocking uploads or rendering."""

import json
import logging
import os
import threading
import time
from contextlib import closing

import httpx

from app import wrapped
from app.acrcloud import Scanning
from app.db import connect
from app.sync.report import reference_file

log = logging.getLogger(__name__)
SCAN_LEASE = 600
SCAN_TIMEOUT = 7200
SYNC_WAIT = 120


class WrappedWorker:
    def __init__(self, path, storage, provider: Scanning):
        self.path = path
        self.storage = storage
        self.provider = provider
        self.grace = int(os.environ.get("SETTOSOCIAL_WRAPPED_GRACE_SECONDS", "900"))
        self.minimum = int(os.environ.get("SETTOSOCIAL_WRAPPED_MIN_CONTRIBUTORS", "5"))
        self.coverage = float(os.environ.get("SETTOSOCIAL_WRAPPED_MIN_COVERAGE", "0.5"))
        if self.grace < 0 or self.minimum < 1 or not 0 <= self.coverage <= 1:
            raise ValueError("Invalid Wrapped publication thresholds")
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.loop, name="wrapped", daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=5)

    def loop(self):
        while not self.stop_event.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("Festival Wrapped worker failed")
            self.stop_event.wait(5)

    def tick(self):
        with closing(connect(self.path)) as conn:
            now = int(time.time())
            wrapped.publish(conn, now, self.grace, self.minimum, self.coverage)
            events = conn.execute("SELECT id FROM events").fetchall()
            for event in events:
                if self.stop_event.is_set():
                    break
                self.process_event(conn, event["id"], now)
            wrapped.publish(
                conn, int(time.time()), self.grace, self.minimum, self.coverage
            )

    def process_event(self, conn, event_id, now):
        rows = conn.execute(
            wrapped.ELIGIBLE + " AND w.clip_id IS NULL AND c.audio_key IS NOT NULL"
            " ORDER BY c.uploaded_at, c.id",
            (event_id,),
        ).fetchall()
        if not rows:
            return
        reference = reference_file(self.path.parent, event_id)
        placements = wrapped.clip_placements(self.path.parent, event_id)
        ref_available = reference.is_file()
        deadline = time.monotonic() + 10
        for row in rows:
            if self.stop_event.is_set() or time.monotonic() >= deadline:
                break
            clip_id = row["id"]
            placement = placements.get(clip_id)
            if (
                ref_available
                and self.provider.linein
                and (placement is None or not placement[0].startswith("reference:"))
                and now - row["uploaded_at"] < SYNC_WAIT
            ):
                continue
            self.process_clip(conn, row, reference, placement, event_id)

    def process_clip(self, conn, row, reference, placement, event_id):
        clip_id = row["id"]
        clock, start, rate = placement or (clip_id, 0.0, 1.0)
        duration = row["duration_s"] or 0
        matches = []
        if clock.startswith("reference:") and self.provider.linein:
            status, found = self.scan(
                conn,
                f"{event_id}:{clock}",
                self.provider.linein,
                reference,
            )
            if status == "pending":
                return
            relative = [
                match
                | {
                    "start": (match["start"] - start) / rate,
                    "end": (match["end"] - start) / rate,
                    "source": "reference",
                }
                for match in found
            ]
            matches = intersect(relative, duration)
        if not matches:
            status, found = self.scan(
                conn,
                clip_id,
                self.provider.recorded,
                self.storage.path(row["audio_key"]),
            )
            if status == "pending":
                return
            matches = intersect(
                [match | {"source": "clip"} for match in found], duration
            )
        self.finish_clip(conn, clip_id, "matched" if matches else status, matches)

    def finish_clip(self, conn, clip_id, status, matches):
        with conn:
            conn.execute(
                """
                INSERT INTO wrapped_clips (clip_id, status, matches, completed_at)
                SELECT id, ?, ?, unixepoch() FROM clips WHERE id = ? AND status NOT IN ('failed', 'withdrawn')
                ON CONFLICT(clip_id) DO NOTHING
                """,
                (
                    status if matches or status == "failed" else "unmatched",
                    json.dumps(matches),
                    clip_id,
                ),
            )

    def scan(self, conn, key, container, path):
        now = int(time.time())
        with conn:
            conn.execute(
                """INSERT INTO music_scans (key, container, region)
                VALUES (?, ?, ?) ON CONFLICT(key) DO NOTHING""",
                (key, container, self.provider.region),
            )
        row = conn.execute("SELECT * FROM music_scans WHERE key = ?", (key,)).fetchone()
        if row["status"] != "pending":
            return row["status"], json.loads(row["matches"])
        lease = now + SCAN_LEASE
        with conn:
            claimed = conn.execute(
                """
                UPDATE music_scans SET due = ?
                WHERE key = ? AND status = 'pending' AND due = ? AND due <= ?
                """,
                (lease, key, row["due"], now),
            ).rowcount
        if not claimed:
            return "pending", []

        remote_id = row["remote_id"]
        matches = None
        status = "pending"
        attempts = row["attempts"]
        delay = 15
        try:
            if remote_id:
                matches = self.provider.result(
                    row["region"], row["container"], remote_id
                )
                if matches is not None:
                    status = "done"
                elif now - row["submitted_at"] >= SCAN_TIMEOUT:
                    status = "failed"
            else:
                remote_id = self.provider.submit(row["region"], row["container"], path)
            attempts = 0
        except (
            httpx.HTTPError,
            OSError,
            ValueError,
            KeyError,
            StopIteration,
            TypeError,
        ) as error:
            attempts += 1
            delay = 30 * attempts
            if attempts >= 3:
                status = "failed"
            log.warning(
                "ACRCloud scan operation failed (%s, attempt %s)",
                type(error).__name__,
                attempts,
            )
        with conn:
            conn.execute(
                """
                UPDATE music_scans SET remote_id = ?, status = ?, matches = ?, due = ?,
                    attempts = ?, submitted_at = COALESCE(submitted_at, ?)
                WHERE key = ? AND due = ?
                """,
                (
                    remote_id,
                    status,
                    json.dumps(matches or []),
                    int(time.time()) + delay,
                    attempts,
                    now if remote_id else None,
                    key,
                    lease,
                ),
            )
        return status, matches or []


def intersect(matches, duration):
    return [
        match | {"start": max(0, match["start"]), "end": min(duration, match["end"])}
        for match in matches
        if max(0, match["start"]) < min(duration, match["end"])
    ]
