"""Internal staff media and rendering API."""

import json
import os
import sqlite3
import tempfile
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from app import audience_analytics, edit, editor_export, prepare, publish, wrapped
from app.db import get_db, now, worker_state
from app.my_uploads import PLAYABLE
from app.pipeline import sync
from app.pipeline.media import MediaError, video_info
from app.pipeline.models import EditPlan, Moment, Style
from app.pipeline.planner import segments_from_picks
from app.pipeline.templates import TEMPLATES, suggest, transitions
from app.settings import data_dir
from app.staff_auth import require_internal_staff
from app.sync import routes as sync_routes
from app.sync.report import result_path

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
    conn: sqlite3.Connection, event_id: int, *, missing_ffmpeg: bool, local: bool
) -> str | None:
    """Why no drafts can be made for the event, or None if they can."""
    if missing_ffmpeg:
        return "ffmpeg isn't installed on the server."
    cameras = {edit.camera(r, local=local) for r in edit.ready_clips(conn, event_id)}
    if len(cameras) < prepare.MIN_CAMERAS:
        what = "uploads" if local or not sync.AVAILABLE else "different people"
        return f"It needs processed clips from at least {prepare.MIN_CAMERAS} {what}."
    return None


def sync_summary(event_id: int, step: dict, clips: list[sqlite3.Row]) -> dict:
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
        **sync_routes.summary(event_id, step),
        "generated_at": generated_at,
        "placed": count["synced"],
        "unsynced": count["unsynced"],
        "pending": count["compressed"],
    }


def posts_of(conn: sqlite3.Connection, render_id: int) -> dict:
    """The last attempt to post the video to each platform."""
    cutoff = (datetime.now(UTC) - timedelta(seconds=publish.STALE_S)).isoformat(
        timespec="seconds"
    )
    out = {}
    for r in conn.execute("SELECT * FROM posts WHERE render_id = ?", (render_id,)):
        post = {k: r[k] for k in ("status", "error", "url")}
        if post["status"] == "posting" and r["updated_at"] < cutoff:
            post |= {
                "status": "failed",
                "error": "Posting was interrupted. Check the account before trying again.",
            }
        out[r["platform"]] = post
    return out


def draft_summary(conn: sqlite3.Connection, render: sqlite3.Row) -> dict:
    """A video waiting for staff, as a line in the list of drafts."""
    plan = json.loads(render["plan"])
    moment = plan["moment"]
    kept = conn.execute(
        "SELECT COUNT(DISTINCT slot) FROM candidates"
        " WHERE render_id = ? AND decision = 'keep'",
        (render["id"],),
    ).fetchone()[0]
    return {
        "id": render["id"],
        # Where in the music it starts, and how long it is.
        "at": moment["start"],
        "seconds": moment["end"] - moment["start"],
        "mood": moment["mood"],
        "slots": plan["slots"],
        "kept": kept,
    }


@router.get("/events/{hashtag}")
def dashboard(
    hashtag: str, conn: Db, request: Request, response: Response,
    view: Literal["wrapped", "analytics"] | None = None,
    genre: Annotated[str | None, Query(max_length=100)] = None,
    metric: Literal["contributors", "clips", "time"] = "contributors",
) -> dict:
    event = find_event(conn, hashtag)
    if view == "wrapped":
        return wrapped.schedule_status(event["hashtag"], conn, request)
    if view == "analytics":
        response.headers["Cache-Control"] = "private, no-store"
        return audience_analytics.summarize(conn, event, genre=genre, metric=metric)
    local = request.app.state.local
    worker_running, has_ffmpeg = worker_state(conn)
    rows = conn.execute(
        """
        SELECT clips.*, contributors.handle, contributors.id AS person
        FROM clips JOIN contributors ON contributors.id = clips.contributor_id
        WHERE contributors.event_id = ?
        ORDER BY clips.created_at DESC, clips.id
        """,
        (event["id"],),
    ).fetchall()
    renders = conn.execute(
        "SELECT * FROM renders WHERE event_id = ? AND status != 'cancelled'"
        " ORDER BY id",
        (event["id"],),
    ).fetchall()

    done = sorted(
        (r for r in renders if r["status"] == "done"),
        key=lambda r: (r["finished_at"] or "", r["id"]),
        reverse=True,
    )
    videos = [
        {
            **json.loads(r["details"]),
            "id": r["id"],
            "created_at": r["finished_at"],
            # Videos made before there were drafts have no segments to choose again.
            "can_reopen": r["plan"] is not None,
            "posts": posts_of(conn, r["id"]),
        }
        for r in done
    ]
    used: dict[str, float] = {}  # clip id -> seconds of it in the newest video
    for s in videos[0]["segments"] if videos else []:
        used[s["clip_id"]] = used.get(s["clip_id"], 0) + s["end"] - s["start"]

    steps = prepare.states(
        conn, data_dir(), event["id"], worker_running=worker_running, local=local
    )
    return {
        "event": {"name": event["name"], "hashtag": event["hashtag"]},
        "worker": {"running": worker_running},
        "sync_available": sync.AVAILABLE,
        "sync": sync_summary(event["id"], steps["sync"], rows),
        "preparation": {k: steps["drafts"][k] for k in ("state", "stage", "error")},
        "drafts": [draft_summary(conn, r) for r in renders if r["status"] == "review"],
        "videos": videos,
        # Which platforms this server has an account for.
        "posting": {name: publish.configured(name) for name in publish.NAMES},
        # Videos asked for that aren't finished: waiting, being made, or failed.
        "jobs": [
            {
                **{k: r[k] for k in ("id", "status", "stage", "error")},
                "can_retry": retry_problem(r) is None,
            }
            for r in renders
            if r["status"] in ("queued", "running", "failed")
        ],
        "blocked": why_not(
            conn,
            event["id"],
            missing_ffmpeg=worker_running and not has_ffmpeg,
            local=local,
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


Decision = Literal["keep", "reject"] | None


@router.put("/events/{hashtag}")
def update_event(
    hashtag: str,
    body: wrapped.Schedule | wrapped.GenerateNow,
    conn: Db,
    request: Request,
    view: Literal["wrapped"],
) -> dict:
    event = find_event(conn, hashtag)
    if isinstance(body, wrapped.GenerateNow):
        return wrapped.generate_now(event["hashtag"], conn, request)
    return wrapped.schedule(event["hashtag"], body, conn)


class Selection(BaseModel):
    """Staff's decision per segment (candidate id). Only the ones listed change; null
    takes a decision back."""

    decisions: dict[int, Decision] = {}


def find_render(conn: sqlite3.Connection, render_id: int) -> sqlite3.Row:
    """A video with segments. Ones made before there were drafts have none."""
    render = conn.execute("SELECT * FROM renders WHERE id = ?", (render_id,)).fetchone()
    if render is None or render["plan"] is None:
        raise HTTPException(404, detail={"message": "We couldn't find this video."})
    return render


def waiting_render(conn: sqlite3.Connection, render_id: int) -> sqlite3.Row:
    """A draft: a video waiting for staff."""
    render = find_render(conn, render_id)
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
    conn.execute("UPDATE renders SET touched = 1 WHERE id = ?", (render_id,))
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
    suggested, why = suggest(
        Moment.model_validate(plan["moment"]),
        plan["slots"],
        plan.get("beats", []),
        plan.get("drops", []),
    )
    problem, automatic = None, []
    try:
        _, automatic = edit.resolve(rows)
    except edit.SelectionError as e:
        problem = str(e)
    return {
        "id": render_id,
        "seconds": plan["moment"]["end"] - start,
        "needed": plan["slots"],
        "kept": sum(
            any(c["decision"] == edit.KEEP for c in s["candidates"])
            for s in slots.values()
        ),
        "automatic": [n + 1 for n in automatic],
        "problem": problem,
        "style": Style.model_validate(plan.get("style", {})).model_dump(),
        "suggestion": {"template": suggested, "reason": why},
        "templates": [
            {"id": key, "name": t.name, "description": t.description}
            for key, t in TEMPLATES.items()
        ],
        "slots": list(slots.values()),
    }


@router.put("/renders/{render_id}/selection")
def save_selection(render_id: int, body: Selection, conn: Db) -> dict:
    conn.execute("BEGIN IMMEDIATE")
    waiting_render(conn, render_id)
    save_decisions(conn, render_id, body.decisions)
    return {"ok": True}


@router.put("/renders/{render_id}/style")
def save_style(render_id: int, body: Style, conn: Db) -> dict:
    """The template of a draft and the small edits on top of it. The cuts and the chosen
    segments stay. `transitions` is keyed by slot, from 0; the first slot has none."""
    conn.execute("BEGIN IMMEDIATE")
    plan = json.loads(waiting_render(conn, render_id)["plan"])
    if body.template not in TEMPLATES:
        raise HTTPException(422, detail={"message": "We don't have this template."})
    if not all(0 < slot < plan["slots"] for slot in body.transitions):
        raise HTTPException(
            422, detail={"message": "Some of these slots aren't part of this video."}
        )
    plan["style"] = body.model_dump()
    conn.execute(
        "UPDATE renders SET plan = ?, touched = 1 WHERE id = ?",
        (json.dumps(plan), render_id),
    )
    conn.commit()
    return {"ok": True}


@router.post("/renders/{render_id}/finish", status_code=202)
def finish_selection(render_id: int, conn: Db, body: Selection | None = None) -> dict:
    """Saves the decisions, if sent, then queues the video. A slot staff left undecided
    gets the best segment they didn't reject; one with nothing left is an error."""
    conn.execute("BEGIN IMMEDIATE")
    waiting_render(conn, render_id)
    worker_running, has_ffmpeg = worker_state(conn)
    # With no worker the video is queued anyway, and the screens say why it waits.
    if worker_running and not has_ffmpeg:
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
        """
        UPDATE renders SET status = 'queued', stage = NULL, queued_at = ?
        WHERE id = ? AND status = 'review'
        """,
        (now(), render_id),
    )
    conn.commit()
    return {"id": render_id, "automatic": [n + 1 for n in automatic]}


def retry_problem(render: sqlite3.Row) -> str | None:
    """Why a failed video can't go back to being a draft, or None if it can."""
    if render["status"] != "failed":
        return "Only a video that failed can be reopened."
    if render["plan"] is None:
        return "This video has no segments to choose."
    return None


@router.post("/renders/{render_id}/retry")
def retry_selection(render_id: int, conn: Db) -> dict:
    """Takes a video that failed while rendering back to 'review', keeping the decisions."""
    conn.execute("BEGIN IMMEDIATE")
    if reason := retry_problem(find_render(conn, render_id)):
        raise HTTPException(409, detail={"message": reason})
    conn.execute(
        """
        UPDATE renders SET status = 'review', stage = NULL, error = NULL,
            finished_at = NULL, touched = 1
        WHERE id = ?
        """,
        (render_id,),
    )
    conn.commit()
    return {"id": render_id}


@router.post("/renders/{render_id}/reopen", status_code=201)
def reopen_video(render_id: int, conn: Db) -> dict:
    """A new draft with a finished video's segments and choices. The video stays."""
    conn.execute("BEGIN IMMEDIATE")
    render = find_render(conn, render_id)
    if render["status"] != "done":
        raise HTTPException(
            409, detail={"message": "Only a finished video can be reopened."}
        )
    draft_id = conn.execute(
        """
        INSERT INTO renders (event_id, status, mode, plan, touched, created_at)
        VALUES (?, 'review', 'manual', ?, 1, ?)
        """,
        (render["event_id"], render["plan"], now()),
    ).lastrowid
    columns = (
        "slot, clip_id, contributor, start_s, end_s, clip_start_s, clip_end_s, "
        "crop_x, transition, is_drop, score, reasons, suggested, decision"
    )
    conn.execute(
        f"INSERT INTO candidates (render_id, {columns})"
        f" SELECT ?, {columns} FROM candidates WHERE render_id = ? ORDER BY id",
        (draft_id, render_id),
    )
    conn.commit()
    return {"id": draft_id}


@router.post("/renders/{render_id}/cancel")
def cancel_selection(render_id: int, conn: Db) -> dict:
    """Discards a draft, or a video that failed."""
    conn.execute("BEGIN IMMEDIATE")
    if find_render(conn, render_id)["status"] != "failed":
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


def finished_video(conn: sqlite3.Connection, render_id: int) -> sqlite3.Row:
    row = conn.execute(
        """
        SELECT renders.*, events.hashtag
        FROM renders JOIN events ON events.id = renders.event_id
        WHERE renders.id = ? AND renders.status = 'done'
        """,
        (render_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, detail={"message": "Video not found."})
    return row


class PostRequest(BaseModel):
    platform: publish.Platform


@router.post("/renders/{render_id}/post", status_code=202)
def post_video(
    render_id: int,
    body: PostRequest,
    conn: Db,
    request: Request,
    tasks: BackgroundTasks,
) -> dict:
    """Starts posting a finished video. The dashboard says how it went."""
    conn.execute("BEGIN IMMEDIATE")
    render = finished_video(conn, render_id)
    name = publish.NAMES[body.platform]
    if not publish.configured(body.platform):
        raise HTTPException(
            409, detail={"message": f"{name} isn't connected on this server."}
        )
    before = posts_of(conn, render_id).get(body.platform)
    if before and before["status"] != "failed":
        raise HTTPException(
            409,
            detail={"message": f"This video is already posted or posting to {name}."},
        )
    video = request.app.state.storage.path(render["video_key"])
    if not video.is_file():
        raise HTTPException(404, detail={"message": "The video file is missing."})
    conn.execute(
        "INSERT OR REPLACE INTO posts (render_id, platform, status, updated_at)"
        " VALUES (?, ?, 'posting', ?)",
        (render_id, body.platform, now()),
    )
    conn.commit()
    tasks.add_task(
        publish.publish,
        request.app.state.db_path,
        render_id,
        body.platform,
        video,
        json.loads(render["details"])["caption"],
        data_dir(),
    )
    return {"status": "posting"}


def timeline_cuts(
    conn: sqlite3.Connection, render: sqlite3.Row, storage
) -> list[editor_export.Cut]:
    """The finished video's segments, each with its place in its original."""
    plan = json.loads(render["plan"])
    chosen, _ = edit.resolve(candidate_rows(conn, render["id"]))
    segments = segments_from_picks([edit.candidate(r) for r in chosen])
    moment = Moment.model_validate(plan["moment"])
    effects = transitions(
        EditPlan(
            moment=moment,
            segments=segments,
            caption="",
            drops=plan.get("drops", []),
            style=Style.model_validate(plan.get("style", {})),
        )
    )
    rows = {(r["clip_id"], r["start_s"]): r for r in chosen}
    found = {}
    cuts = []
    for segment, effect in zip(segments, effects, strict=True):
        first = rows[segment.clip_id, segment.start]
        if segment.clip_id not in found:
            clip = conn.execute(
                "SELECT storage_key FROM clips WHERE id = ?", (segment.clip_id,)
            ).fetchone()
            path = storage.path(clip["storage_key"])
            found[segment.clip_id] = path, video_info(path)
        path, info = found[segment.clip_id]
        length = first["clip_end_s"] - first["clip_start_s"]
        cuts.append(
            editor_export.Cut(
                path=path,
                info=info,
                start=segment.start - moment.start,
                end=segment.end - moment.start,
                source=first["clip_start_s"],
                rate=(first["end_s"] - first["start_s"]) / length if length else 1.0,
                crop_x=segment.crop_x,
                effect=effect.kind,
            )
        )
    return cuts


@router.get("/renders/{render_id}/export")
def export_video(
    render_id: int, target: editor_export.Target, conn: Db, request: Request
) -> FileResponse:
    """A zip with the video's timeline and media, for Premiere Pro or DaVinci Resolve."""
    render = finished_video(conn, render_id)
    if render["plan"] is None:
        raise HTTPException(
            409, detail={"message": "This video has no segments to export."}
        )
    storage = request.app.state.storage
    title = f"{render['hashtag']}_{render_id}"
    handle, name = tempfile.mkstemp(prefix="settosocial_export_", suffix=".zip")
    os.close(handle)
    out = Path(name)
    try:
        editor_export.write_package(
            out,
            target,
            title,
            timeline_cuts(conn, render, storage),
            storage.path(render["video_key"]),
            json.loads(render["details"])["caption"],
        )
    except (MediaError, OSError, edit.SelectionError, TypeError) as e:
        out.unlink(missing_ok=True)
        raise HTTPException(
            409,
            detail={
                "message": "Some of this video's footage isn't available any more."
            },
        ) from e
    return FileResponse(
        out,
        media_type="application/zip",
        filename=f"{title}_{target}.zip",
        headers={"Cache-Control": "private, no-store"},
        background=BackgroundTask(out.unlink, missing_ok=True),
    )
