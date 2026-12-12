"""Fan upload page API (spec I-1 to I-5).

A resumable upload works in three calls:

1. POST /api/events/{hashtag}/clips checks the fan's details and the file's limits,
   and returns a clip id, a secret token and the offset to send from.
2. PATCH /api/clips/{id}/upload appends bytes at Upload-Offset. Bytes that arrive
   before a dropped connection are kept.
3. GET /api/clips/{id}/upload says how many bytes the server has, so the client can
   continue from there.

A fan is identified by a random device id that the upload page keeps in the browser.
Starting again with the same device id, file name and size continues the same clip,
so a fan whose page closed can pick the same video and carry on.
"""

import asyncio
import hashlib
import hmac
import re
import secrets
import sqlite3
import uuid
from pathlib import PurePath
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field
from starlette.requests import ClientDisconnect

from app import media
from app.db import get_db, now
from app.storage import LocalStorage

MAX_BYTES = 2 * 1024**3
MIN_SECONDS = 5
MAX_SECONDS = 5 * 60
MAX_CLIPS = 20
CHUNK_BYTES = 8 * 1024**2
EXTENSIONS = {".mp4", ".mov"}

# Changing the wording means changing the version, so each contributor's record says
# which text they agreed to (spec section 6).
CONSENT_VERSION = "2026-12-12"
CONSENT_TEXT = (
    "I filmed these videos myself and I am 18 or over. I let the organizer edit "
    "and publish them with credit to me. I keep ownership of my videos."
)

HANDLE_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")

router = APIRouter(prefix="/api")
Db = Annotated[sqlite3.Connection, Depends(get_db)]

# One upload at a time per clip. A single API process is enough for the demo.
_locks: dict[str, asyncio.Lock] = {}


def reject(limit: str, message: str, status: int = 422) -> HTTPException:
    """An error the upload page shows as is. `limit` names the rule that was broken."""
    return HTTPException(status, detail={"limit": limit, "message": message})


def storage(request: Request) -> LocalStorage:
    return request.app.state.storage


def format_bytes(n: int) -> str:
    if n >= 1024**3:
        return f"{n / 1024**3:.1f} GB"
    return f"{n / 1024**2:.0f} MB"


def format_seconds(s: float) -> str:
    if s < 60:
        return f"{s:.1f} seconds"
    return f"{int(s // 60)} min {int(s % 60)} s"


def check_duration(seconds: float) -> str | None:
    """The rejection message, or None if the duration is allowed."""
    # A little slack for phones that stop a "5 s" clip at 4.97 s.
    if seconds < MIN_SECONDS - 0.1:
        return f"This video is {format_seconds(seconds)} long. Clips must be at least {MIN_SECONDS} seconds."
    if seconds > MAX_SECONDS + 0.5:
        return f"This video is {format_seconds(seconds)} long. Clips can be at most 5 minutes."
    return None


def find_event(conn: sqlite3.Connection, hashtag: str) -> sqlite3.Row:
    event = conn.execute(
        "SELECT * FROM events WHERE hashtag = ?", (hashtag.lstrip("#"),)
    ).fetchone()
    if event is None:
        raise HTTPException(404, detail={"message": "We couldn't find this event."})
    return event


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def authorized_clip(
    conn: sqlite3.Connection, clip_id: str, authorization: str | None
) -> sqlite3.Row:
    clip = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    token = (authorization or "").removeprefix("Bearer ").strip()
    if (
        clip is None
        or not token
        or not hmac.compare_digest(hash_token(token), clip["token_hash"])
    ):
        # The same answer for an unknown clip and a wrong token.
        raise HTTPException(404, detail={"message": "Upload not found."})
    return clip


def progress(clip: sqlite3.Row, store: LocalStorage) -> dict:
    return {
        "clip_id": clip["id"],
        "offset": store.size(clip["storage_key"])
        if clip["status"] == "uploading"
        else clip["size_bytes"],
        "size": clip["size_bytes"],
        "status": clip["status"],
        "failure_reason": clip["failure_reason"],
        "duration_s": clip["duration_s"],
        "preview_bytes": store.size(clip["preview_key"])
        if clip["preview_key"]
        else None,
    }


@router.get("/events/{hashtag}")
def get_event(hashtag: str, conn: Db) -> dict:
    event = find_event(conn, hashtag)
    return {
        "name": event["name"],
        "hashtag": event["hashtag"],
        "open": event["status"] == "open",
        "consent": {"version": CONSENT_VERSION, "text": CONSENT_TEXT},
        "limits": {
            "extensions": sorted(EXTENSIONS),
            "max_bytes": MAX_BYTES,
            "min_seconds": MIN_SECONDS,
            "max_seconds": MAX_SECONDS,
            "max_clips": MAX_CLIPS,
        },
    }


class StartUpload(BaseModel):
    # Random and kept in the browser. It also guards resuming, so it must be unguessable.
    device_id: str = Field(pattern=r"^[A-Za-z0-9-]{16,64}$")
    # The upload page doesn't ask for these at the moment. The API still takes them.
    email: EmailStr | None = None
    handle: str | None = Field(default=None, max_length=40)
    handle_platform: Literal["instagram", "tiktok"] | None = None
    consent: bool = False
    consent_version: str | None = None
    filename: str = Field(min_length=1, max_length=255)
    size: int
    # Read by the browser when it can. The server checks the real file at the end.
    duration_s: float | None = None


@router.post("/events/{hashtag}/clips", status_code=201)
def start_upload(hashtag: str, body: StartUpload, conn: Db, request: Request) -> dict:
    event = find_event(conn, hashtag)
    if event["status"] != "open":
        raise reject("closed", "Uploads for this event are closed.", 409)

    # The upload page doesn't ask for consent at the moment, so it's optional. When it
    # isn't given, nothing is recorded: later steps can tell those clips apart.
    consented = body.consent
    if consented and body.consent_version != CONSENT_VERSION:
        raise reject(
            "consent",
            "The consent text has changed. Reload the page and read it again.",
        )

    handle = (body.handle or "").strip().lstrip("@") or None
    platform = body.handle_platform if handle else None
    if handle and not HANDLE_RE.fullmatch(handle):
        raise reject(
            "handle",
            "A handle can only have letters, numbers, dots and underscores, up to 30 characters.",
        )
    if handle and platform is None:
        raise reject("handle", "Say whether your handle is on Instagram or TikTok.")

    ext = PurePath(body.filename).suffix.lower()
    if ext not in EXTENSIONS:
        raise reject("type", "Only MP4 and MOV videos can be uploaded.")
    if body.size <= 0:
        raise reject("size", "This file is empty.")
    if body.size > MAX_BYTES:
        raise reject(
            "size",
            f"This file is {format_bytes(body.size)}. The limit is {format_bytes(MAX_BYTES)} per clip.",
        )
    if body.duration_s is not None and (message := check_duration(body.duration_s)):
        raise reject("duration", message)

    timestamp = now()
    contributor_id = conn.execute(
        """
        INSERT INTO contributors
            (event_id, device_id, email, handle, handle_platform,
             consent_version, consented_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (event_id, device_id) DO UPDATE SET
            -- Leaving something out later doesn't erase what was given earlier.
            email = COALESCE(excluded.email, email),
            handle = COALESCE(excluded.handle, handle),
            handle_platform = COALESCE(excluded.handle_platform, handle_platform),
            consent_version = COALESCE(excluded.consent_version, consent_version),
            consented_at = COALESCE(excluded.consented_at, consented_at)
        RETURNING id
        """,
        (
            event["id"],
            body.device_id,
            body.email,
            handle,
            platform,
            CONSENT_VERSION if consented else None,
            timestamp if consented else None,
            timestamp,
        ),
    ).fetchone()[0]

    store = storage(request)
    token = secrets.token_urlsafe(32)
    clip = conn.execute(
        """
        SELECT * FROM clips
        WHERE contributor_id = ? AND original_name = ? AND size_bytes = ? AND status = 'uploading'
        """,
        (contributor_id, body.filename, body.size),
    ).fetchone()

    if clip is not None:
        # Same fan, same file: continue it. The old token stops working.
        conn.execute(
            "UPDATE clips SET token_hash = ?, updated_at = ? WHERE id = ?",
            (hash_token(token), timestamp, clip["id"]),
        )
        clip_id, key = clip["id"], clip["storage_key"]
    else:
        used = conn.execute(
            """
            SELECT COUNT(*) FROM clips
            WHERE contributor_id = ? AND status NOT IN ('failed', 'withdrawn')
            """,
            (contributor_id,),
        ).fetchone()[0]
        if used >= MAX_CLIPS:
            raise reject(
                "count",
                f"You've already sent {MAX_CLIPS} clips to this event, which is the limit.",
            )
        clip_id = uuid.uuid4().hex
        key = f"{event['id']}/{clip_id}/original{ext}"
        store.create(key)
        conn.execute(
            """
            INSERT INTO clips
                (id, contributor_id, original_name, size_bytes, storage_key,
                 status, token_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'uploading', ?, ?, ?)
            """,
            (
                clip_id,
                contributor_id,
                body.filename,
                body.size,
                key,
                hash_token(token),
                timestamp,
                timestamp,
            ),
        )
    conn.commit()

    return {
        "clip_id": clip_id,
        "token": token,
        "offset": store.size(key),
        "size": body.size,
        "chunk_size": CHUNK_BYTES,
        "status": "uploading",
    }


@router.get("/clips/{clip_id}/upload")
def upload_status(
    clip_id: str,
    conn: Db,
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    clip = authorized_clip(conn, clip_id, authorization)
    return {
        **progress(clip, storage(request)),
        # False when this server has no ffmpeg, so the page stops waiting for a copy.
        "can_compress": request.app.state.worker.find_ffmpeg() is not None,
    }


@router.get("/clips/{clip_id}/preview")
def preview(
    clip_id: str,
    conn: Db,
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> FileResponse:
    """The compressed copy, for the fan to watch what they sent."""
    clip = authorized_clip(conn, clip_id, authorization)
    if not clip["preview_key"]:
        raise HTTPException(
            404, detail={"message": "The compressed copy isn't ready yet."}
        )
    return FileResponse(
        storage(request).path(clip["preview_key"]), media_type="video/mp4"
    )


@router.patch("/clips/{clip_id}/upload")
async def upload_chunk(
    clip_id: str,
    conn: Db,
    request: Request,
    upload_offset: Annotated[int, Header(alias="Upload-Offset")],
    authorization: Annotated[str | None, Header()] = None,
) -> dict:
    clip = authorized_clip(conn, clip_id, authorization)
    store = storage(request)
    if clip["status"] != "uploading":
        # Already finished, for example a retry after the last reply was lost.
        return progress(clip, store)

    lock = _locks.setdefault(clip_id, asyncio.Lock())
    if lock.locked():
        raise HTTPException(
            409,
            detail={"message": "This clip is already uploading. Try again shortly."},
        )

    async with lock:
        key, total = clip["storage_key"], clip["size_bytes"]
        offset = store.size(key)
        if upload_offset != offset:
            raise HTTPException(
                409,
                detail={
                    "message": "The upload continues from a different point.",
                    "offset": offset,
                },
            )

        overflow = False
        try:
            with store.open_append(key) as f:
                async for piece in request.stream():
                    room = total - offset
                    if len(piece) > room:
                        f.write(piece[:room])
                        offset = total
                        overflow = True
                        break
                    f.write(piece)
                    offset += len(piece)
        except ClientDisconnect:
            pass  # Keep what arrived. The client asks for the offset and continues.

        if overflow:
            fail(
                conn, store, clip, "The file changed while it was uploading. Try again."
            )
        elif offset == total:
            finish(conn, store, clip)
            request.app.state.worker.notify()
    _locks.pop(clip_id, None)

    clip = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    return progress(clip, store)


def fail(
    conn: sqlite3.Connection, store: LocalStorage, clip: sqlite3.Row, reason: str
) -> None:
    store.delete(clip["storage_key"])
    conn.execute(
        "UPDATE clips SET status = 'failed', failure_reason = ?, updated_at = ? WHERE id = ?",
        (reason, now(), clip["id"]),
    )
    conn.commit()


def finish(conn: sqlite3.Connection, store: LocalStorage, clip: sqlite3.Row) -> None:
    try:
        duration = media.read_duration(store.path(clip["storage_key"]))
    except media.NotAVideo:
        fail(conn, store, clip, "This isn't a playable MP4 or MOV video.")
        return
    if message := check_duration(duration):
        fail(conn, store, clip, message)
        return
    # The next step, the compressed copy (spec II), isn't built yet, so the clip waits
    # here. When it is, it moves on to "compressing".
    conn.execute(
        "UPDATE clips SET status = 'uploaded', duration_s = ?, updated_at = ? WHERE id = ?",
        (duration, now(), clip["id"]),
    )
    conn.commit()
