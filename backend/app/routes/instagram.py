from __future__ import annotations

import hmac
import json

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app import instagram_verification
from app.config import InstagramSettings
from app.instagram import (
    DEFAULT_REPLY,
    extract_story_mentions,
    incoming_messages,
    process_story_mentions,
)
from app.instagram_tokens import (
    InvalidInviteTokenError,
    InvitePayload,
    verify_invite_token,
    verify_webhook_signature,
)
from app.staff_auth import Db, StaffSession, require_internal_staff, require_owner

router = APIRouter(prefix="/api")
router.include_router(instagram_verification.router)


def get_instagram_settings() -> InstagramSettings:
    return InstagramSettings.from_env()


@router.get("/webhooks/instagram")
def verify_instagram_webhook(
    hub_mode: str | None = Query(default=None, alias="hub.mode"),
    hub_verify_token: str | None = Query(default=None, alias="hub.verify_token"),
    hub_challenge: str | None = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    settings = get_instagram_settings()
    if not settings.webhook_verify_token:
        raise HTTPException(
            status_code=503, detail="Instagram webhook verify token is not configured"
        )

    if (
        hub_mode == "subscribe"
        and hub_verify_token is not None
        and hub_challenge is not None
        and hub_verify_token.isascii()
        and hmac.compare_digest(hub_verify_token, settings.webhook_verify_token)
    ):
        return PlainTextResponse(content=hub_challenge, status_code=200)

    raise HTTPException(status_code=403, detail="Webhook verification failed")


@router.post("/webhooks/instagram")
async def receive_instagram_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict[str, str | int]:
    settings = get_instagram_settings()
    if not settings.app_secret:
        raise HTTPException(
            status_code=503, detail="Instagram app secret is not configured"
        )

    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_webhook_signature(raw_body, signature, settings.app_secret):
        raise HTTPException(status_code=403, detail="Invalid webhook signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400, detail="Webhook payload must be a JSON object"
        )

    path = getattr(request.app.state, "db_path", None)
    if path and settings.can_process_mentions:
        for sender, message in incoming_messages(payload, settings.account_id):
            value = message.get("text")
            if isinstance(value, str) and len(value) <= 64:
                phrase = value.strip().upper()
                if instagram_verification.PHRASE.fullmatch(phrase):
                    background_tasks.add_task(
                        instagram_verification.reply_to_challenge,
                        path,
                        sender,
                        phrase,
                        settings,
                    )

    events = extract_story_mentions(payload, settings.account_id)
    if events and settings.can_process_mentions:
        background_tasks.add_task(
            process_story_mentions,
            events,
            settings,
            db_path=getattr(request.app.state, "db_path", None),
        )

    return {
        "status": "ok",
        "queued": len(events) if settings.can_process_mentions else 0,
    }


@router.get("/instagram/invite")
def resolve_instagram_invite(
    response: Response,
    token: str = Query(..., min_length=1),
) -> dict[str, str | int]:
    payload = checked_invite(token)
    response.headers["Cache-Control"] = "no-store"
    return {"username": payload.username, "expires_at": payload.exp}


def checked_invite(token: str) -> InvitePayload:
    settings = get_instagram_settings()
    if not settings.invite_secret:
        raise HTTPException(
            status_code=503, detail="Instagram invite secret is not configured"
        )

    try:
        return verify_invite_token(token, settings.invite_secret)
    except InvalidInviteTokenError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class InviteRequest(BaseModel):
    token: str = Field(min_length=1, max_length=2048)


@router.post("/instagram/invite/preview")
def preview_invite(body: InviteRequest, response: Response) -> dict:
    return resolve_instagram_invite(response, body.token)


@router.post("/instagram/invite/confirm")
def confirm_invite(body: InviteRequest, conn: Db, response: Response) -> dict:
    payload = checked_invite(body.token)
    with conn:
        participant = conn.execute(
            """
            INSERT INTO instagram_participants (igsid, username, registered_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(igsid) DO UPDATE SET
                registered_at = COALESCE(instagram_participants.registered_at, excluded.registered_at)
            RETURNING username
            """,
            (payload.igsid, payload.username),
        ).fetchone()
    response.headers["Cache-Control"] = "no-store"
    return {"username": participant["username"]}


class ReplyUpdate(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@router.get("/admin/instagram")
def instagram_overview(response: Response, staff: StaffSession, conn: Db) -> dict:
    require_internal_staff(staff)
    response.headers["Cache-Control"] = "no-store"
    reply = conn.execute("SELECT message FROM instagram_reply WHERE id = 1").fetchone()
    participants = conn.execute(
        """
        SELECT igsid, username, last_mention_at, registered_at
        FROM instagram_participants
        WHERE last_mention_at IS NOT NULL
        ORDER BY last_mention_at DESC, igsid
        """
    )
    return {
        "participants": [dict(row) for row in participants],
        "message": reply["message"] if reply else DEFAULT_REPLY,
        "can_edit": staff.role == "owner",
    }


@router.put("/admin/instagram")
def update_instagram_reply(body: ReplyUpdate, staff: StaffSession, conn: Db) -> dict:
    require_owner(staff)
    message = body.message.strip()
    if not message:
        raise HTTPException(422, "Enter a reply message.")
    with conn:
        conn.execute(
            """
            INSERT INTO instagram_reply (id, message) VALUES (1, ?)
            ON CONFLICT(id) DO UPDATE SET message = excluded.message
            """,
            (message,),
        )
    return {"message": message}
