from __future__ import annotations

import hmac
import json

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, Response
from fastapi.responses import PlainTextResponse

from app.config import InstagramSettings
from app.instagram import extract_story_mentions, process_story_mentions
from app.instagram_tokens import (
    InvalidInviteTokenError,
    verify_invite_token,
    verify_webhook_signature,
)

router = APIRouter(prefix="/api")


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

    events = extract_story_mentions(payload, settings.account_id)
    if events and settings.can_process_mentions:
        background_tasks.add_task(process_story_mentions, events, settings)

    return {
        "status": "ok",
        "queued": len(events) if settings.can_process_mentions else 0,
    }


@router.get("/instagram/invite")
def resolve_instagram_invite(
    response: Response,
    token: str = Query(..., min_length=1),
) -> dict[str, str | int]:
    settings = get_instagram_settings()
    if not settings.invite_secret:
        raise HTTPException(
            status_code=503, detail="Instagram invite secret is not configured"
        )

    try:
        payload = verify_invite_token(token, settings.invite_secret)
    except InvalidInviteTokenError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    response.headers["Cache-Control"] = "no-store"
    return {"username": payload.username, "expires_at": payload.exp}
