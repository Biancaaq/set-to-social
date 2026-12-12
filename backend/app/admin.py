"""Internal staff media and rendering API."""

import json
import sqlite3
from collections import Counter
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app import demo, edit
from app.db import get_db, now
from app.my_uploads import PLAYABLE
from app.pipeline import sync
from app.settings import data_dir
from app.staff_auth import require_internal_staff
from app.sync import routes as sync_routes
from app.sync.report import result_path

# Fewer cameras than this cannot make a video.
MIN_CAMERAS = 2

Db = Annotated[sqlite3.Connection, Depends(get_db)]
router = APIRouter(prefix="/api/admin", dependencies=[Depends(require_internal_staff)])


def find_event(conn: sqlite3.Connection, hashtag: str) -> sqlite3.Row:
    event = conn.execute(
        "SELECT * FROM events WHERE hashtag = ?", (hashtag.lstrip("#"),)
    ).fetchone()
    if event is None:
        raise HTTPException(404, detail={"message": "We couldn't find this event."})
    return event


@router.get("/events")
def events(
    conn: Db,
    response: Response,
    view: Literal["events", "uploads"] = "events",
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> list[dict] | dict:
    """Keep the pipeline event picker; optionally list uploaded clips across all events."""
    response.headers["Cache-Control"] = "private, no-store"
    if view == "uploads":
        return all_uploads(conn, offset)
    rows = conn.execute(
        """
        SELECT e.name, e.hashtag
        FROM events e
        LEFT JOIN contributors p ON p.event_id = e.id
        LEFT JOIN clips c ON c.contributor_id = p.id AND c.status != 'failed'
        GROUP BY e.id ORDER BY MAX(c.created_at) DESC NULLS LAST, e.id DESC
        """
    )
    return [dict(row) for row in rows]


def all_uploads(conn: Db, offset: int) -> dict:
    page_size = 24
    rows = conn.execute(
        """
        SELECT c.id, c.original_name AS name, c.status, e.name AS event,
               e.hashtag AS event_hashtag, p.handle AS uploader
        FROM clips c JOIN contributors p ON p.id = c.contributor_id
        JOIN events e ON e.id = p.event_id
        ORDER BY c.created_at DESC, c.id DESC
        LIMIT ? OFFSET ?
        """,
        (page_size + 1, offset),
    ).fetchall()
    return {
        "clips": [
            dict(row)
            | {
                "video_url": (
                    f"/api/admin/clips/{row['id']}/preview?source=playback"
                    if row["status"] in PLAYABLE
                    else None
                )
            }
            for row in rows[:page_size]
        ],
        "next_offset": offset + page_size if len(rows) > page_size else None,
    }


def why_not(
    conn: sqlite3.Connection, event_id: int, has_ffmpeg: bool, *, use_demo: bool = False
) -> str | None:
    """Why a video can't be requested now, or None if it can."""
    if not has_ffmpeg:
        return "ffmpeg isn't installed on the server."
    busy = conn.execute(
        "SELECT 1 FROM renders WHERE event_id = ? AND status IN ('queued', 'running')",
        (event_id,),
    ).fetchone()
    if busy:
        return "A video is already being made."
    if (
        len(
            {
                edit.camera(r, use_demo=use_demo)
                for r in edit.ready_clips(conn, event_id)
            }
        )
        < MIN_CAMERAS
    ):
        what = "uploads" if use_demo or not sync.AVAILABLE else "different people"
        return f"It needs processed clips from at least {MIN_CAMERAS} {what}."
    return None


def sync_summary(request: Request, event_id: int, clips: list[sqlite3.Row]) -> dict:
    job = sync_routes.job_for(request, event_id)
    generated_at = None
    try:
        report = json.loads(
            result_path(data_dir(), event_id).read_text(encoding="utf-8")
        )
        value = report.get("generated_at")
        generated_at = value if isinstance(value, str) else None
    except (OSError, ValueError, AttributeError):
        pass
    count = Counter(c["status"] for c in clips)
    return {
        **sync_routes.status_for(job, event_id),
        "generated_at": generated_at,
        "placed": count["synced"],
        "unsynced": count["unsynced"],
        "pending": count["compressed"],
    }


@router.get("/events/{hashtag}")
def dashboard(hashtag: str, conn: Db, request: Request) -> dict:
    event = find_event(conn, hashtag)
    has_ffmpeg = request.app.state.worker.find_ffmpeg() is not None
    rows = conn.execute(
        """
        SELECT clips.*, contributors.handle, contributors.id AS person
        FROM clips JOIN contributors ON contributors.id = clips.contributor_id
        WHERE contributors.event_id = ?
        ORDER BY clips.created_at DESC, clips.id
        """,
        (event["id"],),
    ).fetchall()

    done = conn.execute(
        """
        SELECT * FROM renders WHERE event_id = ? AND status = 'done'
        ORDER BY id DESC LIMIT 1
        """,
        (event["id"],),
    ).fetchone()
    latest = conn.execute(
        "SELECT * FROM renders WHERE event_id = ? ORDER BY id DESC LIMIT 1",
        (event["id"],),
    ).fetchone()

    video = None
    used: dict[str, float] = {}  # clip id -> seconds of it in the video
    if done:
        details = json.loads(done["details"])
        for s in details["segments"]:
            used[s["clip_id"]] = used.get(s["clip_id"], 0) + s["end"] - s["start"]
        video = {**details, "id": done["id"], "created_at": done["finished_at"]}

    return {
        "event": {"name": event["name"], "hashtag": event["hashtag"]},
        "sync_available": sync.AVAILABLE,
        "sync": sync_summary(request, event["id"], rows),
        "video": video,
        "job": {
            **{k: latest[k] for k in ("id", "status", "stage", "error", "mode")},
            "planned": latest["plan"] is not None,
            "can_retry": retry_problem(latest) is None,
        }
        if latest
        else None,
        "blocked": why_not(
            conn, event["id"], has_ffmpeg, use_demo=request.app.state.local_demo
        ),
        "clips": [
            {
                "id": r["id"],
                "name": r["original_name"],
                "from": f"@{r['handle']}" if r["handle"] else f"Fan {r['person']}",
                "size": r["size_bytes"],
                "duration_s": r["duration_s"],
                "status": r["status"],
                "failure_reason": r["failure_reason"],
                "created_at": r["created_at"],
                "has_preview": bool(r["preview_key"]),
                "used_seconds": used.get(r["id"]),
            }
            for r in rows
        ],
    }


class NewVideo(BaseModel):
    """auto: made without staff. manual, mix: stops for staff to choose the segments."""

    mode: Literal["auto", "manual", "mix"] = "auto"


@router.post("/events/{hashtag}/renders", status_code=201)
def request_video(
    hashtag: str, conn: Db, request: Request, body: NewVideo | None = None
) -> dict:
    event = find_event(conn, hashtag)
    mode = (body or NewVideo()).mode
    # Taken before the check, so two clicks at once can't queue two videos.
    conn.execute("BEGIN IMMEDIATE")
    has_ffmpeg = request.app.state.worker.find_ffmpeg() is not None
    if reason := why_not(
        conn, event["id"], has_ffmpeg, use_demo=request.app.state.local_demo
    ):
        raise HTTPException(409, detail={"message": reason})
    # A video still waiting for staff's choice is dropped for the new one.
    conn.execute(
        """
        UPDATE renders SET status = 'cancelled', finished_at = ?
        WHERE event_id = ? AND status = 'review'
        """,
        (now(), event["id"]),
    )
    render_id = conn.execute(
        "INSERT INTO renders (event_id, status, mode, created_at) VALUES (?, 'queued', ?, ?)",
        (event["id"], mode, now()),
    ).lastrowid
    worker = request.app.state.worker
    if request.app.state.local_demo and mode != "auto":
        # Demo segments take no work to find, so they're ready with this answer instead
        # of waiting in the worker's queue behind the clips still being compressed.
        try:
            planned = demo.plan_video(
                event,
                edit.ready_clips(conn, event["id"]),
                worker.storage,
                worker.storage.root,
                lambda text: None,
            )
        except edit.CannotMakeVideo as e:
            raise HTTPException(409, detail={"message": str(e)}) from e
        worker.save_plan(conn, render_id, planned)
    else:
        conn.commit()
        worker.notify()
    return {"id": render_id}


Decision = Literal["keep", "reject"] | None


class Selection(BaseModel):
    """Staff's decision per segment (candidate id). Only the ones listed change; null
    takes a decision back."""

    decisions: dict[int, Decision] = {}


def waiting_render(conn: sqlite3.Connection, render_id: int) -> sqlite3.Row:
    """A video that stopped for staff to choose its segments."""
    render = conn.execute("SELECT * FROM renders WHERE id = ?", (render_id,)).fetchone()
    if render is None or render["mode"] == "auto":
        raise HTTPException(404, detail={"message": "We couldn't find this video."})
    if render["status"] != "review":
        raise HTTPException(
            409, detail={"message": "This video isn't waiting for a choice."}
        )
    return render


def candidate_rows(conn: sqlite3.Connection, render_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM candidates WHERE render_id = ? ORDER BY slot, id", (render_id,)
    ).fetchall()


def save_decisions(
    conn: sqlite3.Connection, render_id: int, decisions: dict[int, Decision]
) -> None:
    """Checks that every id is a segment of this video and no slot ends up with two kept,
    then stores them. Nothing is stored if anything is wrong."""
    rows = candidate_rows(conn, render_id)
    if set(decisions) - {r["id"] for r in rows}:
        raise HTTPException(
            422,
            detail={"message": "Some of these segments aren't part of this video."},
        )
    conn.executemany(
        "UPDATE candidates SET decision = ? WHERE id = ? AND render_id = ?",
        [(d, cid, render_id) for cid, d in decisions.items()],
    )
    if bad := edit.conflicts(candidate_rows(conn, render_id)):
        conn.rollback()
        raise HTTPException(
            422,
            detail={
                "message": f"Keep only one segment for each slot. Slot {', '.join(bad)} has more."
            },
        )
    conn.commit()


@router.get("/renders/{render_id}/review")
def review(render_id: int, conn: Db) -> dict:
    """The segments to choose from, slot by slot, with the decisions so far and what would
    happen if staff finished now."""
    render = waiting_render(conn, render_id)
    plan = json.loads(render["plan"])
    start = plan["moment"]["start"]
    rows = conn.execute(
        """
        SELECT candidates.*, contributors.handle, contributors.id AS person
        FROM candidates
        JOIN clips ON clips.id = candidates.clip_id
        JOIN contributors ON contributors.id = clips.contributor_id
        WHERE candidates.render_id = ?
        ORDER BY candidates.slot, candidates.suggested DESC, candidates.score DESC,
            candidates.id
        """,
        (render_id,),
    ).fetchall()
    slots: dict[int, dict] = {}
    for r in rows:
        slot = slots.setdefault(
            r["slot"],
            {
                "slot": r["slot"],
                "at": r["start_s"] - start,
                "length": r["end_s"] - r["start_s"],
                "candidates": [],
            },
        )
        slot["candidates"].append(
            {
                "id": r["id"],
                "clip_id": r["clip_id"],
                "from": f"@{r['handle']}" if r["handle"] else f"Fan {r['person']}",
                "clip_start": r["clip_start_s"],
                "clip_end": r["clip_end_s"],
                "score": r["score"],
                "reasons": json.loads(r["reasons"]),
                "suggested": bool(r["suggested"]),
                "decision": r["decision"],
            }
        )
    problem, automatic = None, []
    try:
        _, automatic = edit.resolve(rows)
    except edit.SelectionError as e:
        problem = str(e)
    return {
        "id": render_id,
        "mode": render["mode"],
        "seconds": plan["moment"]["end"] - start,
        "needed": plan["slots"],
        "kept": sum(
            any(c["decision"] == edit.KEEP for c in s["candidates"])
            for s in slots.values()
        ),
        "automatic": [n + 1 for n in automatic],
        "problem": problem,
        "slots": list(slots.values()),
    }


@router.put("/renders/{render_id}/selection")
def save_selection(render_id: int, body: Selection, conn: Db) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    waiting_render(conn, render_id)
    save_decisions(conn, render_id, body.decisions)
    return {"ok": True}


@router.post("/renders/{render_id}/finish", status_code=202)
def finish_selection(
    render_id: int, request: Request, conn: Db, body: Selection | None = None
) -> dict:
    """Saves the decisions, if sent, then renders the video from them. A slot staff left
    undecided gets the best segment they didn't reject; one with nothing left is an error."""
    conn.execute("BEGIN IMMEDIATE")
    waiting_render(conn, render_id)
    if request.app.state.worker.find_ffmpeg() is None:
        raise HTTPException(
            409, detail={"message": "ffmpeg isn't installed on the server."}
        )
    if body and body.decisions:
        save_decisions(conn, render_id, body.decisions)
        conn.execute("BEGIN IMMEDIATE")
    try:
        _, automatic = edit.resolve(candidate_rows(conn, render_id))
    except edit.SelectionError as e:
        raise HTTPException(422, detail={"message": str(e)}) from e
    conn.execute(
        "UPDATE renders SET status = 'queued', stage = NULL WHERE id = ? AND status = 'review'",
        (render_id,),
    )
    conn.commit()
    request.app.state.worker.notify()
    return {"id": render_id, "automatic": [n + 1 for n in automatic]}


def retry_problem(render: sqlite3.Row) -> str | None:
    """Why a failed video can't go back to choosing its segments, or None if it can.

    `render` must be the event's newest one: a newer video would clash with it."""
    if render["status"] != "failed":
        return "Only a video that failed can be reopened."
    if render["mode"] == "auto":
        return "This video had no segments to choose."
    if render["plan"] is None:
        return "The segments were never found, so there is nothing to reopen. Make a new video."
    return None


@router.post("/renders/{render_id}/retry")
def retry_selection(render_id: int, conn: Db) -> dict:
    """Takes a video that failed while rendering back to 'review', keeping the decisions."""
    conn.execute("BEGIN IMMEDIATE")
    render = conn.execute("SELECT * FROM renders WHERE id = ?", (render_id,)).fetchone()
    if render is None or render["mode"] == "auto":
        raise HTTPException(404, detail={"message": "We couldn't find this video."})
    if reason := retry_problem(render):
        raise HTTPException(409, detail={"message": reason})
    newest = conn.execute(
        "SELECT MAX(id) FROM renders WHERE event_id = ?", (render["event_id"],)
    ).fetchone()[0]
    if newest != render_id:
        raise HTTPException(
            409, detail={"message": "A newer video has been requested since."}
        )
    conn.execute(
        """
        UPDATE renders SET status = 'review', stage = NULL, error = NULL,
            finished_at = NULL
        WHERE id = ?
        """,
        (render_id,),
    )
    conn.commit()
    return {"id": render_id}


@router.post("/renders/{render_id}/cancel")
def cancel_selection(render_id: int, conn: Db) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    waiting_render(conn, render_id)
    conn.execute(
        "UPDATE renders SET status = 'cancelled', finished_at = ? WHERE id = ?",
        (now(), render_id),
    )
    conn.commit()
    return {"ok": True}


@router.get("/clips/{clip_id}/preview")
def clip_preview(
    clip_id: str,
    conn: Db,
    request: Request,
    source: Literal["preview", "playback"] = "preview",
) -> FileResponse:
    clip = conn.execute(
        "SELECT preview_key, storage_key, status FROM clips WHERE id = ?", (clip_id,)
    ).fetchone()
    missing = HTTPException(404, detail={"message": "This clip has no preview."})
    if clip is None:
        raise missing
    key = clip["preview_key"]
    if source == "playback":
        if clip["status"] not in PLAYABLE:
            raise missing
        key = key or clip["storage_key"]
    if not key:
        raise missing
    path = request.app.state.storage.path(key)
    if not path.is_file():
        raise missing
    content_type = "video/quicktime" if path.suffix.lower() == ".mov" else "video/mp4"
    return FileResponse(
        path, media_type=content_type, headers={"Cache-Control": "private, no-store"}
    )


@router.get("/renders/{render_id}/video")
def video_file(
    render_id: int, conn: Db, request: Request, download: bool = False
) -> FileResponse:
    row = conn.execute(
        """
        SELECT renders.video_key, events.hashtag
        FROM renders JOIN events ON events.id = renders.event_id
        WHERE renders.id = ? AND renders.status = 'done'
        """,
        (render_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"message": "Video not found."})
    return FileResponse(
        request.app.state.storage.path(row["video_key"]),
        media_type="video/mp4",
        filename=f"{row['hashtag']}_{render_id}.mp4" if download else None,
    )
