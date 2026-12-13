"""Account-scoped upload listing and short-lived browser playback sessions."""

import hashlib
import secrets
import sqlite3
import time
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Query, Request, Response

from app.db import get_db
from app.staff_auth import Identity
from app.upload_auth import require_upload_email
from app.wrapped import recap

router = APIRouter(prefix="/api/events/me/clips")
COOKIE = "__Secure-ssc_fan_video"
Db = Annotated[sqlite3.Connection, Depends(get_db)]
PLAYABLE = ("uploaded", "compressing", "compressed", "synced", "unsynced")
LIMIT = 24


def digest(session: str) -> str:
    return hashlib.sha256(session.encode()).hexdigest()


def discard(conn: Db, session: str | None) -> None:
    if session and len(session) == 43:
        conn.execute(
            "DELETE FROM fan_video_sessions WHERE token_hash = ?", (digest(session),)
        )


@router.get("")
def list_clips(
    conn: Db,
    request: Request,
    response: Response,
    identity: Annotated[Identity | None, Depends(require_upload_email)],
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    previous: Annotated[str | None, Cookie(alias=COOKIE)] = None,
    wrapped_event: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
) -> dict:
    if wrapped_event is not None:
        return recap(wrapped_event, conn, request, response, identity)
    now = int(time.time())
    if not identity or identity.expires <= now:
        raise HTTPException(401, detail={"message": "Sign in to see your videos."})
    rows = conn.execute(
        """
        SELECT clips.id, clips.original_name AS name, clips.status, clips.created_at,
               events.name AS event, events.hashtag AS event_hashtag,
               EXISTS (SELECT 1 FROM wrapped_events WHERE event_id = events.id)
                   AS wrapped_enabled
        FROM contributors JOIN clips ON clips.contributor_id = contributors.id
        JOIN events ON events.id = contributors.event_id
        WHERE contributors.firebase_uid = ?
        ORDER BY clips.created_at DESC, clips.id DESC
        LIMIT ? OFFSET ?
        """,
        (identity.uid, LIMIT + 1, offset),
    ).fetchall()

    session = secrets.token_urlsafe(32)
    expires = min(identity.expires, now + 3600)
    with conn:
        conn.execute("DELETE FROM fan_video_sessions WHERE expires <= ?", (now,))
        discard(conn, previous)
        conn.execute(
            "INSERT INTO fan_video_sessions (token_hash, firebase_uid, expires) VALUES (?, ?, ?)",
            (digest(session), identity.uid, expires),
        )
    response.set_cookie(
        COOKIE,
        session,
        max_age=expires - now,
        path="/api",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "private, no-store"
    return {
        "clips": [
            dict(row)
            | {
                "wrapped_enabled": request.app.state.wrapped_recognition
                or bool(row["wrapped_enabled"]),
                "video_url": f"/api/clips/{row['id']}/preview"
                if row["status"] in PLAYABLE
                else None,
            }
            for row in rows[:LIMIT]
        ],
        "next_offset": offset + LIMIT if len(rows) > LIMIT else None,
    }


@router.delete("", status_code=204)
def sign_out(
    conn: Db,
    session: Annotated[str | None, Cookie(alias=COOKIE)] = None,
) -> Response:
    with conn:
        discard(conn, session)
    response = Response(status_code=204, headers={"Cache-Control": "private, no-store"})
    response.delete_cookie(
        COOKIE, path="/api", secure=True, httponly=True, samesite="strict"
    )
    return response


def owned_video(conn: Db, clip_id: str, session: str | None) -> sqlite3.Row:
    missing = HTTPException(404, detail={"message": "Video not found."})
    if not session or len(session) != 43:
        raise missing
    row = conn.execute(
        """
        SELECT clips.storage_key, clips.preview_key, clips.status
        FROM fan_video_sessions AS view
        JOIN contributors ON contributors.firebase_uid = view.firebase_uid
        JOIN clips ON clips.contributor_id = contributors.id
        WHERE view.token_hash = ? AND view.expires > ? AND clips.id = ?
        """,
        (digest(session), int(time.time()), clip_id),
    ).fetchone()
    if row is None or row["status"] not in PLAYABLE:
        raise missing
    return row
