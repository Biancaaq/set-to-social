"""Staff screen API for sync: start a run, follow it, read the result, play the clips.

These are staff routes: they show other people's footage. There is no staff sign-in
yet, so they are not in the production gateway's allow-list on purpose.
"""

import json
import logging
import re
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from app.compress import find_ffmpeg
from app.db import connect, get_db, now
from app.settings import data_dir
from app.staff_auth import require_internal_staff
from app.sync.engine import MAX_NUDGE_MS
from app.sync.export import ExportError, export_dir, export_event
from app.sync.report import reference_file, result_path, run_event_sync
from app.uploads import find_event, storage

log = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/admin/sync", dependencies=[Depends(require_internal_staff)]
)
Db = Annotated[sqlite3.Connection, Depends(get_db)]
CLIP_ID = re.compile(r"[0-9a-f]{32}")
_lock = threading.Lock()


@dataclass
class Job:
    running: bool = False
    done: int = 0
    total: int = 0
    error: str | None = None


def job_for(request: Request, event_id: int) -> Job:
    return job_in(request.app, event_id)


def job_in(app: FastAPI, event_id: int) -> Job:
    with _lock:
        jobs = app.state.__dict__.setdefault("sync_jobs", {})
        return jobs.setdefault(event_id, Job())


MAX_REFERENCE_BYTES = 4 * 1024**3


def status_for(job: Job, event_id: int) -> dict:
    return {
        "running": job.running,
        "done": job.done,
        "total": job.total,
        "error": job.error,
        # A soundboard recording makes sync match every clip to it (spec IV-1).
        "has_reference": reference_file(data_dir(), event_id).is_file(),
    }


@router.get("/events/{hashtag}/status")
def status(hashtag: str, request: Request, conn: Db) -> dict:
    event_id = find_event(conn, hashtag)["id"]
    return status_for(job_for(request, event_id), event_id)


def nudges(conn: sqlite3.Connection) -> dict[str, float]:
    """Staff's corrections in seconds, by clip id."""
    rows = conn.execute("SELECT clip_id, nudge_ms FROM clip_nudges").fetchall()
    return {r["clip_id"]: r["nudge_ms"] / 1000 for r in rows}


@router.get("/events/{hashtag}/results")
def results(hashtag: str, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    path = result_path(data_dir(), event["id"])
    if not path.is_file():
        raise HTTPException(404, detail={"message": "Sync has not been run yet."})
    report = json.loads(path.read_text(encoding="utf-8"))
    report.setdefault(
        "mode", "clips"
    )  # results saved before there was a soundboard mode
    saved = nudges(conn)
    for group in report["groups"]:
        group.setdefault("origin", 0.0)
        for clip in group["clips"]:
            clip["nudge"] = saved.get(clip["id"], 0.0)
    return report


class Nudge(BaseModel):
    nudge_ms: int = Field(ge=-MAX_NUDGE_MS, le=MAX_NUDGE_MS)


@router.put("/clips/{clip_id}/nudge")
def set_nudge(clip_id: str, body: Nudge, conn: Db) -> dict:
    """Shift a clip on the timeline by up to 200 ms either way. 0 clears it."""
    if not CLIP_ID.fullmatch(clip_id):
        raise HTTPException(404)
    if conn.execute("SELECT 1 FROM clips WHERE id = ?", (clip_id,)).fetchone() is None:
        raise HTTPException(404)
    if body.nudge_ms == 0:
        conn.execute("DELETE FROM clip_nudges WHERE clip_id = ?", (clip_id,))
    else:
        conn.execute(
            "INSERT INTO clip_nudges (clip_id, nudge_ms, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT (clip_id) DO UPDATE SET nudge_ms = excluded.nudge_ms,"
            " updated_at = excluded.updated_at",
            (clip_id, body.nudge_ms, now()),
        )
    conn.commit()
    return {"clip_id": clip_id, "nudge_ms": body.nudge_ms}


@router.post("/events/{hashtag}/run", status_code=202)
def run(hashtag: str, request: Request, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    if find_ffmpeg() is None:
        raise HTTPException(
            503, detail={"message": "ffmpeg is not installed, so audio can't be read."}
        )
    job = job_for(request, event["id"])
    if not start_sync(job, event["id"]):
        raise HTTPException(409, detail={"message": "Sync is already running."})
    return status_for(job, event["id"])


def start_sync(job: Job, event_id: int) -> bool:
    """Runs sync for the event on its own thread. False if it is already running."""
    with _lock:
        if job.running:
            return False
        job.running, job.done, job.total, job.error = True, 0, 0, None

    def progress(done: int, total: int) -> None:
        job.done, job.total = done, total

    root = data_dir()

    def work() -> None:
        try:
            run_event_sync(root, event_id, progress)
        except Exception as e:  # shown to staff, so keep it readable
            log.exception("sync failed")
            job.error = str(e) if str(e) else "Sync failed. See the API log."
        finally:
            job.running = False

    threading.Thread(target=work, name="sync", daemon=True).start()
    return True


def sync_new_clips(app: FastAPI) -> None:
    """Syncs, without anybody asking, each event with processed clips the last sync
    hasn't seen. The worker calls this when it has nothing else to do."""
    with closing(connect(app.state.db_path)) as conn:
        rows = conn.execute(
            """
            SELECT ct.event_id, c.id, c.status
            FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
            WHERE c.status IN ('uploaded', 'compressing')
               OR (c.audio_key IS NOT NULL
                   AND c.status IN ('compressed', 'synced', 'unsynced'))
            """
        ).fetchall()
    events: dict[int, list[sqlite3.Row]] = {}
    for row in rows:
        events.setdefault(row["event_id"], []).append(row)
    # A run that failed isn't repeated until the clips waiting for one change.
    tried = app.state.__dict__.setdefault("sync_tried", {})
    for event_id, clips in events.items():
        new = frozenset(c["id"] for c in clips if c["status"] == "compressed")
        arriving = any(c["status"] in ("uploaded", "compressing") for c in clips)
        if arriving or len(clips) < 2 or not new or tried.get(event_id) == new:
            continue
        if start_sync(job_in(app, event_id), event_id):
            tried[event_id] = new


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


@router.post("/events/{hashtag}/groups/{group_id}/export")
def export(hashtag: str, group_id: int, conn: Db) -> dict:
    """Write event.json for the edit pipeline and say how to run it."""
    event = find_event(conn, hashtag)
    root = data_dir()
    try:
        event_json = export_event(root, event["id"], group_id)
    except ExportError as e:
        raise HTTPException(404, detail={"message": str(e)}) from e
    videos = export_dir(root, event["id"], group_id) / "videos"
    return {
        "event_json": str(event_json),
        "command": f'uv run --directory backend python -m app.pipeline.run "{event_json}" "{videos}"',
    }


@router.put("/events/{hashtag}/reference", status_code=204)
async def upload_reference(hashtag: str, request: Request, conn: Db) -> None:
    """Store the soundboard recording (spec I-7). The body is the file itself, streamed
    to disk, because these are big. Any format ffmpeg reads will do."""
    path = reference_file(data_dir(), find_event(conn, hashtag)["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    size = 0
    try:
        with part.open("wb") as out:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_REFERENCE_BYTES:
                    raise HTTPException(
                        413, detail={"message": "The recording is larger than 4 GB."}
                    )
                out.write(chunk)
        if size == 0:
            raise HTTPException(422, detail={"message": "The file is empty."})
        part.replace(path)
    except ClientDisconnect:
        part.unlink(missing_ok=True)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


@router.delete("/events/{hashtag}/reference", status_code=204)
def delete_reference(hashtag: str, conn: Db) -> None:
    reference_file(data_dir(), find_event(conn, hashtag)["id"]).unlink(missing_ok=True)
