"""Staff screen API for sync: start a run, follow it, read the result, play the clips.

These are staff routes: they show other people's footage. There is no staff sign-in
yet, so they are not in the production gateway's allow-list on purpose.
"""

import json
import logging
import re
import sqlite3
import threading
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from app.compress import find_ffmpeg
from app.db import get_db
from app.settings import data_dir
from app.sync.report import result_path, run_event_sync
from app.uploads import find_event, storage

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/sync")
Db = Annotated[sqlite3.Connection, Depends(get_db)]
CLIP_ID = re.compile(r"[0-9a-f]{32}")
_lock = threading.Lock()


@dataclass
class Job:
    running: bool = False
    done: int = 0
    total: int = 0
    error: str | None = None


def _job(request: Request, event_id: int) -> Job:
    with _lock:
        jobs = request.app.state.__dict__.setdefault("sync_jobs", {})
        return jobs.setdefault(event_id, Job())


def _status(job: Job) -> dict:
    return {
        "running": job.running,
        "done": job.done,
        "total": job.total,
        "error": job.error,
    }


@router.get("/events/{hashtag}/status")
def status(hashtag: str, request: Request, conn: Db) -> dict:
    return _status(_job(request, find_event(conn, hashtag)["id"]))


@router.get("/events/{hashtag}/results")
def results(hashtag: str, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    path = result_path(data_dir(), event["id"])
    if not path.is_file():
        raise HTTPException(404, detail={"message": "Sync has not been run yet."})
    return json.loads(path.read_text(encoding="utf-8"))


@router.post("/events/{hashtag}/run", status_code=202)
def run(hashtag: str, request: Request, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    if find_ffmpeg() is None:
        raise HTTPException(
            503, detail={"message": "ffmpeg is not installed, so audio can't be read."}
        )
    job = _job(request, event["id"])
    with _lock:
        if job.running:
            raise HTTPException(409, detail={"message": "Sync is already running."})
        job.running, job.done, job.total, job.error = True, 0, 0, None

    def progress(done: int, total: int) -> None:
        job.done, job.total = done, total

    def work() -> None:
        try:
            run_event_sync(data_dir(), event["id"], progress)
        except Exception as e:  # shown to staff, so keep it readable
            log.exception("sync failed")
            job.error = str(e) if str(e) else "Sync failed. See the API log."
        finally:
            job.running = False

    threading.Thread(target=work, name="sync", daemon=True).start()
    return _status(job)


@router.get("/clips/{clip_id}/preview")
def preview(clip_id: str, request: Request, conn: Db) -> FileResponse:
    """The compressed copy of a clip. FileResponse answers range requests, so the
    browser can seek."""
    if not CLIP_ID.fullmatch(clip_id):
        raise HTTPException(404)
    row = conn.execute(
        "SELECT preview_key FROM clips WHERE id = ?", (clip_id,)
    ).fetchone()
    if row is None or not row["preview_key"]:
        raise HTTPException(404)
    path = storage(request).path(row["preview_key"])
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="video/mp4")
