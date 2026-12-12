from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

from app import db
from app.config import InstagramSettings
from app.instagram_tokens import build_invite_url, create_invite_token

logger = logging.getLogger(__name__)

GRAPH_BASE_URL = "https://graph.facebook.com"
REQUEST_TIMEOUT_SECONDS = 10.0
MAX_SEEN_MESSAGE_IDS = 1000

# Bounded in-memory deduplication cache for single-worker runs.
# Move to SQLite/Redis when running multiple backend workers.
_seen_message_ids: OrderedDict[str, None] = OrderedDict()


@dataclass(frozen=True)
class StoryMentionEvent:
    sender_igsid: str
    message_id: str | None


class InstagramMessagingClient(Protocol):
    async def fetch_username(self, igsid: str) -> str: ...

    async def send_dm(self, recipient_igsid: str, text: str) -> None: ...


class InstagramClient:
    """Minimal async client for the Instagram API with Unified Login."""

    def __init__(
        self, settings: InstagramSettings, timeout: float = REQUEST_TIMEOUT_SECONDS
    ) -> None:
        self._settings = settings
        self._timeout = timeout

    async def fetch_username(self, igsid: str) -> str:
        url = f"{GRAPH_BASE_URL}/{self._settings.graph_api_version}/{igsid}"
        params = {
            "fields": "username",
        }
        async with httpx.AsyncClient(
            timeout=self._timeout,
            headers={"Authorization": f"Bearer {self._settings.access_token}"},
        ) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        username = data.get("username")
        if not isinstance(username, str) or not username:
            raise ValueError("Instagram profile response did not include a username")
        return username

    async def send_dm(self, recipient_igsid: str, text: str) -> None:
        url = f"{GRAPH_BASE_URL}/{self._settings.graph_api_version}/{self._settings.account_id}/messages"
        body = {
            "recipient": {"id": recipient_igsid},
            "message": {"text": text},
        }
        async with httpx.AsyncClient(
            timeout=self._timeout,
            headers={"Authorization": f"Bearer {self._settings.access_token}"},
        ) as client:
            response = await client.post(url, json=body)
            response.raise_for_status()


def clear_seen_message_ids() -> None:
    """Clear the in-memory deduplication cache (used in tests)."""
    _seen_message_ids.clear()


def _mark_message_seen(message_id: str | None) -> bool:
    """Return True if this message ID is new and mark it seen; False if duplicate."""
    if not message_id:
        return True
    if message_id in _seen_message_ids:
        return False
    _seen_message_ids[message_id] = None
    while len(_seen_message_ids) > MAX_SEEN_MESSAGE_IDS:
        _seen_message_ids.popitem(last=False)
    return True


def incoming_messages(
    payload: dict[str, Any], account_id: str
) -> Iterator[tuple[str, dict[str, Any]]]:
    if payload.get("object") != "instagram":
        return

    entries = payload.get("entry")
    if not isinstance(entries, list):
        return

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        messaging_items = entry.get("messaging")
        if not isinstance(messaging_items, list):
            continue

        for item in messaging_items:
            if not isinstance(item, dict):
                continue
            recipient = item.get("recipient")
            if not isinstance(recipient, dict) or recipient.get("id") != account_id:
                continue
            message = item.get("message")
            if not isinstance(message, dict) or message.get("is_echo"):
                continue

            sender = item.get("sender")
            sender_id = sender.get("id") if isinstance(sender, dict) else None
            if isinstance(sender_id, str) and sender_id and sender_id != account_id:
                yield sender_id, message


def extract_story_mentions(
    payload: dict[str, Any], account_id: str
) -> list[StoryMentionEvent]:
    """Extract Story mentions without storing ephemeral media URLs."""
    events = []
    for sender_id, message in incoming_messages(payload, account_id):
        attachments = message.get("attachments")
        if not isinstance(attachments, list):
            continue

        has_story_mention = any(
            isinstance(attachment, dict) and attachment.get("type") == "story_mention"
            for attachment in attachments
        )
        if not has_story_mention:
            continue

        raw_mid = message.get("mid")
        message_id = raw_mid if isinstance(raw_mid, str) and raw_mid else None
        events.append(StoryMentionEvent(sender_igsid=sender_id, message_id=message_id))

    return events


DEFAULT_REPLY = "Thanks for tagging us! This is an automated reply."


def format_invite_message(
    username: str, invite_url: str, message: str = DEFAULT_REPLY
) -> str:
    return (
        f"{message} Open your personal link to continue with @{username}: {invite_url}"
    )


async def process_story_mentions(
    events: list[StoryMentionEvent],
    settings: InstagramSettings,
    client: InstagramMessagingClient | None = None,
    *,
    db_path: Path | None = None,
) -> None:
    """Resolve usernames, mint signed invite URLs, and reply to each story mention."""
    if not events or not settings.can_process_mentions:
        return

    api_client: InstagramMessagingClient = client or InstagramClient(settings)
    for event in events:
        if not _mark_message_seen(event.message_id):
            logger.info(
                "Skipping duplicate Instagram story mention mid=%s", event.message_id
            )
            continue

        try:
            username = await api_client.fetch_username(event.sender_igsid)
            message = DEFAULT_REPLY
            if db_path is not None:
                with closing(db.connect(db_path)) as conn, conn:
                    conn.execute(
                        """
                        INSERT INTO instagram_participants (igsid, username, last_mention_at)
                        VALUES (?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(igsid) DO UPDATE SET
                            username = excluded.username,
                            last_mention_at = excluded.last_mention_at
                        """,
                        (event.sender_igsid, username),
                    )
                    reply = conn.execute(
                        "SELECT message FROM instagram_reply WHERE id = 1"
                    ).fetchone()
                    if reply:
                        message = reply["message"]
            token = create_invite_token(
                igsid=event.sender_igsid,
                username=username,
                secret=settings.invite_secret,
                ttl_seconds=settings.invite_ttl_seconds,
            )
            invite_url = build_invite_url(
                settings.app_base_url, settings.invite_path, token
            )
            await api_client.send_dm(
                event.sender_igsid, format_invite_message(username, invite_url, message)
            )
        except Exception:
            logger.exception(
                "Failed to process Instagram story mention for sender_igsid=%s",
                event.sender_igsid,
            )
