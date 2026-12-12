import hashlib
import hmac
import logging
import re
import secrets
import time
from contextlib import closing
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from app import db
from app.config import InstagramSettings
from app.instagram import InstagramClient
from app.instagram_tokens import create_invite_token
from app.staff_auth import Db

router = APIRouter(prefix="/instagram/verification")
logger = logging.getLogger(__name__)
TTL = 600
MAX_ATTEMPTS = 5
PHRASE = re.compile(r"VERIFY [A-F0-9]{16}")


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def code_for(secret: str, phrase: str, igsid: str) -> str:
    value = hmac.digest(
        secret.encode(), f"instagram-dm:{phrase}:{igsid}".encode(), "sha256"
    )
    return f"{int.from_bytes(value[:8], 'big') % 1_000_000:06d}"


class VerificationStart(BaseModel):
    username: str = Field(pattern=r"^@?[A-Za-z0-9._]{1,30}$")


@router.post("/start")
def start(body: VerificationStart, conn: Db, response: Response) -> dict:
    settings = InstagramSettings.from_env()
    if not settings.can_process_mentions or not settings.app_secret:
        raise HTTPException(503, "Instagram verification is unavailable.")
    key = secrets.token_urlsafe(32)
    phrase = "VERIFY " + secrets.token_hex(8).upper()
    now = int(time.time())
    with conn:
        conn.execute("DELETE FROM instagram_dm_challenges WHERE expires <= ?", (now,))
        if (
            conn.execute("SELECT COUNT(*) FROM instagram_dm_challenges").fetchone()[0]
            >= 5000
        ):
            raise HTTPException(
                429, "Verification is busy. Try again in a few minutes."
            )
        conn.execute(
            "INSERT INTO instagram_dm_challenges (phrase, browser_key, username, expires) VALUES (?, ?, ?, ?)",
            (phrase, digest(key), body.username.lstrip("@").lower(), now + TTL),
        )
    response.headers["Cache-Control"] = "no-store"
    return {"phrase": phrase, "key": key, "expires_in": TTL}


class VerificationConfirm(BaseModel):
    key: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code: str = Field(pattern=r"^[0-9]{6}$")


@router.post("/confirm")
def confirm(body: VerificationConfirm, conn: Db, response: Response) -> dict:
    settings = InstagramSettings.from_env()
    if not settings.invite_secret:
        raise HTTPException(503, "Instagram verification is unavailable.")
    key_hash = digest(body.key)
    now = int(time.time())
    token = None
    with conn:
        challenge = conn.execute(
            """
            UPDATE instagram_dm_challenges SET attempts = attempts + 1
            WHERE browser_key = ? AND expires > ? AND attempts < ? AND igsid IS NOT NULL
            RETURNING phrase, username, igsid
            """,
            (key_hash, now, MAX_ATTEMPTS),
        ).fetchone()
        if challenge and hmac.compare_digest(
            body.code,
            code_for(settings.invite_secret, challenge["phrase"], challenge["igsid"]),
        ):
            conn.execute(
                "DELETE FROM instagram_dm_challenges WHERE browser_key = ?", (key_hash,)
            )
            conn.execute(
                """
                INSERT INTO instagram_participants (igsid, username, registered_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(igsid) DO UPDATE SET
                    username = excluded.username,
                    registered_at = COALESCE(registered_at, excluded.registered_at)
                """,
                (challenge["igsid"], challenge["username"]),
            )
            token = create_invite_token(
                challenge["igsid"],
                challenge["username"],
                settings.invite_secret,
                settings.invite_ttl_seconds,
            )
    if token is None:
        raise HTTPException(
            400, "The code is incorrect, expired, or not ready. Start again if needed."
        )
    response.headers["Cache-Control"] = "no-store"
    return {"token": token}


async def reply_to_challenge(
    path: Path, sender: str, phrase: str, settings: InstagramSettings
) -> None:
    try:
        with closing(db.connect(path)) as conn:
            challenge = conn.execute(
                "SELECT username FROM instagram_dm_challenges WHERE phrase = ? AND expires > ? AND igsid IS NULL",
                (phrase, int(time.time())),
            ).fetchone()
            if challenge is None:
                return
            client = InstagramClient(settings)
            username = await client.fetch_username(sender)
            if username.lower() != challenge["username"]:
                return
            with conn:
                claimed = conn.execute(
                    "UPDATE instagram_dm_challenges SET igsid = ? WHERE phrase = ? AND expires > ? AND igsid IS NULL",
                    (sender, phrase, int(time.time())),
                ).rowcount
            if claimed:
                code = code_for(settings.invite_secret, phrase, sender)
                try:
                    await client.send_dm(
                        sender,
                        f"Your Set-to-Social verification code is {code}. Enter it on the upload page. This is an automated reply.",
                    )
                except Exception:
                    with conn:
                        conn.execute(
                            "UPDATE instagram_dm_challenges SET igsid = NULL WHERE phrase = ? AND igsid = ?",
                            (phrase, sender),
                        )
                    raise
    except Exception:  # noqa: BLE001 - webhook replies must not interrupt other events
        logger.warning("Instagram verification reply failed", exc_info=False)
