"""Concert replay API.

Public routes (`/api/replay`) show an event's footage as a replay, but only once staff
has published it: fans uploaded this footage to the organizer, not to the world.
Staff routes (`/api/admin/replay`) build the lineup, correct it and publish.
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
from pydantic import BaseModel, Field, model_validator

from app.db import get_db, now
from app.replay import recognize
from app.replay.build import NothingToBuild, build_replay
from app.replay.groups import replay_groups
from app.replay.model import live_clips, load_concert
from app.replay.recognize import RecognizerError
from app.settings import data_dir
from app.staff_auth import require_internal_staff
from app.sync.report import result_path
from app.uploads import find_event, storage

log = logging.getLogger(__name__)
Db = Annotated[sqlite3.Connection, Depends(get_db)]
CLIP_ID = re.compile(r"[0-9a-f]{32}")
NOT_FOUND = {"message": "We couldn't find this replay."}

public = APIRouter(prefix="/api/replay")
staff = APIRouter(
    prefix="/api/admin/replay", dependencies=[Depends(require_internal_staff)]
)


def _published(conn: sqlite3.Connection, hashtag: str) -> sqlite3.Row:
    event = find_event(conn, hashtag)
    if not event["replay_published"]:
        raise HTTPException(404, detail=NOT_FOUND)  # same answer as for a missing event
    return event


@public.get("/events")
def list_events(conn: Db) -> list[dict]:
    """The concerts that can be watched."""
    shows = []
    for event in conn.execute(
        "SELECT * FROM events WHERE replay_published = 1 ORDER BY created_at DESC"
    ).fetchall():
        concert = load_concert(conn, data_dir(), event)
        if not concert["segments"]:
            continue
        artists = [a["name"] for a in concert["artists"] if a["name"]]
        shows.append(
            {
                "name": event["name"],
                "hashtag": event["hashtag"],
                "artists": artists,
                "songs": len(concert["segments"]),
                "cameras": sum(len(g["clips"]) for g in concert["groups"]),
                "duration": sum(g["duration"] for g in concert["groups"]),
            }
        )
    return shows


@public.get("/events/{hashtag}")
def concert(hashtag: str, conn: Db) -> dict:
    return load_concert(conn, data_dir(), _published(conn, hashtag))


@public.get("/clips/{clip_id}/video")
def video(clip_id: str, request: Request, conn: Db) -> FileResponse:
    """The compressed copy of a clip, for a published replay. Answers range requests,
    so the player can jump around in it."""
    if not CLIP_ID.fullmatch(clip_id):
        raise HTTPException(404)
    row = conn.execute(
        """SELECT c.preview_key, ct.event_id, e.replay_published FROM clips c
           JOIN contributors ct ON ct.id = c.contributor_id
           JOIN events e ON e.id = ct.event_id WHERE c.id = ?""",
        (clip_id,),
    ).fetchone()
    if row is None or not row["replay_published"]:
        raise HTTPException(404)
    if clip_id not in live_clips(conn, row["event_id"]):
        raise HTTPException(404)  # withdrawn since
    path = storage(request).path(row["preview_key"])
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="video/mp4")


# --- staff ---------------------------------------------------------------------


@dataclass
class Job:
    running: bool = False
    done: int = 0
    total: int = 0
    error: str | None = None


_lock = threading.Lock()


def _job(request: Request, event_id: int) -> Job:
    with _lock:
        jobs = request.app.state.__dict__.setdefault("replay_jobs", {})
        return jobs.setdefault(event_id, Job())


def _segment_rows(conn: sqlite3.Connection, event_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM segments WHERE event_id = ? ORDER BY group_id, start_s",
        (event_id,),
    )
    return [
        {
            "id": r["id"],
            "group": r["group_id"],
            "start": r["start_s"],
            "end": r["end_s"],
            "artist": r["artist"],
            "title": r["title"],
            "source": r["source"],
        }
        for r in rows
    ]


@staff.get("/events/{hashtag}")
def overview(hashtag: str, request: Request, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    job = _job(request, event["id"])
    concert_ = load_concert(conn, data_dir(), event)
    return {
        "published": bool(event["replay_published"]),
        "has_sync": result_path(data_dir(), event["id"]).is_file(),
        "can_recognize": recognize.from_env() is not None,
        "job": {
            "running": job.running,
            "done": job.done,
            "total": job.total,
            "error": job.error,
        },
        "groups": [
            {"id": g["id"], "duration": g["duration"], "cameras": len(g["clips"])}
            for g in concert_["groups"]
        ],
        "segments": _segment_rows(conn, event["id"]),
    }


@staff.post("/events/{hashtag}/build", status_code=202)
def build(hashtag: str, request: Request, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    if not result_path(data_dir(), event["id"]).is_file():
        raise HTTPException(
            409,
            detail={"message": "Run sync first: the replay is built from its result."},
        )
    job = _job(request, event["id"])
    with _lock:
        if job.running:
            raise HTTPException(
                409, detail={"message": "The lineup is already being made."}
            )
        job.running, job.done, job.total, job.error = True, 0, 0, None

    def progress(done: int, total: int) -> None:
        job.done, job.total = done, total

    def work() -> None:
        try:
            build_replay(data_dir(), event["id"], recognize.from_env(), progress)
        except (NothingToBuild, RecognizerError) as e:
            job.error = str(e)
        except Exception:
            log.exception("replay build failed")
            job.error = "Making the lineup failed. See the API log."
        finally:
            job.running = False

    threading.Thread(target=work, name="replay", daemon=True).start()
    return {"running": True}


Label = Annotated[str | None, Field(default=None, max_length=120)]


class SegmentBody(BaseModel):
    group: int
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    artist: Label = None
    title: Label = None

    @model_validator(mode="after")
    def _ordered(self) -> "SegmentBody":
        if self.end <= self.start:
            raise ValueError("A song has to end after it starts.")
        return self


def _clean(text: str | None) -> str | None:
    return (text or "").strip() or None


def _group_keys(event_id: int) -> dict[int, str]:
    """Sync's groups for the event, as group number -> key."""
    path = result_path(data_dir(), event_id)
    if not path.is_file():
        return {}
    report = json.loads(path.read_text(encoding="utf-8"))
    return {g["id"]: g["key"] for g in replay_groups(report)}


@staff.post("/events/{hashtag}/segments", status_code=201)
def add_segment(hashtag: str, body: SegmentBody, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    keys = _group_keys(event["id"])
    if body.group not in keys:
        raise HTTPException(
            422, detail={"message": "There is no such group of footage."}
        )
    cur = conn.execute(
        "INSERT INTO segments (event_id, group_id, start_s, end_s, artist, title,"
        " source, created_at, group_key) VALUES (?, ?, ?, ?, ?, ?, 'staff', ?, ?)",
        (
            event["id"],
            body.group,
            body.start,
            body.end,
            _clean(body.artist),
            _clean(body.title),
            now(),
            keys[body.group],
        ),
    )
    conn.commit()
    return {"id": cur.lastrowid}


@staff.put("/segments/{segment_id}", status_code=204)
def edit_segment(segment_id: int, body: SegmentBody, conn: Db) -> None:
    """Whatever staff saves becomes theirs: a rebuild leaves it alone."""
    cur = conn.execute(
        "UPDATE segments SET start_s = ?, end_s = ?, artist = ?, title = ?,"
        " source = 'staff' WHERE id = ? AND group_id = ?",
        (
            body.start,
            body.end,
            _clean(body.artist),
            _clean(body.title),
            segment_id,
            body.group,
        ),
    )
    if cur.rowcount == 0:
        raise HTTPException(404)
    conn.commit()


@staff.delete("/segments/{segment_id}", status_code=204)
def delete_segment(segment_id: int, conn: Db) -> None:
    conn.execute("DELETE FROM segments WHERE id = ?", (segment_id,))
    conn.commit()


class Publish(BaseModel):
    published: bool


@staff.put("/events/{hashtag}/published", status_code=204)
def publish(hashtag: str, body: Publish, conn: Db) -> None:
    event = find_event(conn, hashtag)
    if body.published and not load_concert(conn, data_dir(), event)["segments"]:
        raise HTTPException(
            409,
            detail={"message": "There is nothing to show yet. Make the lineup first."},
        )
    conn.execute(
        "UPDATE events SET replay_published = ? WHERE id = ?",
        (int(body.published), event["id"]),
    )
    conn.commit()
