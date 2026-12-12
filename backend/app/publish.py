"""Posting a finished video to the organizer's Instagram and TikTok accounts.

Instagram: published as a Reel through the Content Publishing API. The file is uploaded
directly (resumable upload), so the video never needs a public address. It needs
INSTAGRAM_ACCESS_TOKEN with the instagram_content_publish permission and
INSTAGRAM_ACCOUNT_ID.

TikTok: sent to the account's inbox through the Content Posting API (scope video.upload).
TikTok only lets an audited app publish directly, so the last step (caption, who can see
it, Post) happens in the TikTok app. It needs TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET
and TIKTOK_REFRESH_TOKEN.
"""

import logging
import os
import time
from contextlib import closing
from pathlib import Path
from typing import Literal

import httpx

from app import db
from app.config import InstagramSettings

log = logging.getLogger(__name__)

Platform = Literal["instagram", "tiktok"]
NAMES: dict[Platform, str] = {"instagram": "Instagram", "tiktok": "TikTok"}

GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com/ig-api-upload"
TIKTOK = "https://open.tiktokapis.com/v2"
CHUNK = 10_000_000  # TikTok takes 5-64 MB a chunk; the last one takes the remainder
POLL_S, POLL_TRIES = 5.0, 60
TIMEOUT = httpx.Timeout(30.0, read=300.0, write=300.0)
# A post still 'posting' after this long was cut off, by a restart for example.
STALE_S = 15 * 60


class PublishError(RuntimeError):
    """The platform didn't take the video. The message is shown to staff as is."""


def configured(platform: Platform) -> bool:
    if platform == "instagram":
        settings = InstagramSettings.from_env()
        return bool(settings.access_token and settings.account_id)
    return all(
        os.getenv(f"TIKTOK_{name}", "").strip()
        for name in ("CLIENT_KEY", "CLIENT_SECRET", "REFRESH_TOKEN")
    )


def _body(response: httpx.Response, platform: Platform) -> dict:
    """The answer's JSON, or PublishError with what the platform said."""
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    error = data.get("error")
    # TikTok sends {"error": {"code": "ok"}} with every successful answer.
    failed = response.is_error or (
        error and not (isinstance(error, dict) and error.get("code") == "ok")
    )
    if failed:
        if isinstance(error, dict):
            said = error.get("message") or error.get("code")
        else:
            said = data.get("error_description") or error
        raise PublishError(
            f"{NAMES[platform]} refused: {said or f'HTTP {response.status_code}'}"
        )
    return data


def publish_instagram(video: Path, caption: str, client: httpx.Client) -> str | None:
    """Publishes a Reel and returns its address, if Instagram gives one."""
    settings = InstagramSettings.from_env()
    base = f"{GRAPH}/{settings.graph_api_version}"
    auth = {"Authorization": f"Bearer {settings.access_token}"}

    container = _body(
        client.post(
            f"{base}/{settings.account_id}/media",
            data={
                "media_type": "REELS",
                "upload_type": "resumable",
                "caption": caption,
            },
            headers=auth,
        ),
        "instagram",
    )["id"]

    with video.open("rb") as file:
        _body(
            client.post(
                f"{RUPLOAD}/{settings.graph_api_version}/{container}",
                content=file,
                headers={
                    "Authorization": f"OAuth {settings.access_token}",
                    "offset": "0",
                    "file_size": str(video.stat().st_size),
                    "Content-Length": str(video.stat().st_size),
                },
            ),
            "instagram",
        )

    for _ in range(POLL_TRIES):
        status = _body(
            client.get(
                f"{base}/{container}", params={"fields": "status_code"}, headers=auth
            ),
            "instagram",
        ).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise PublishError("Instagram couldn't process the video.")
        time.sleep(POLL_S)
    else:
        raise PublishError("Instagram took too long to process the video.")

    media = _body(
        client.post(
            f"{base}/{settings.account_id}/media_publish",
            data={"creation_id": container},
            headers=auth,
        ),
        "instagram",
    )["id"]
    # The Reel is up now, so failing to fetch its address is not a failed post.
    try:
        return _body(
            client.get(f"{base}/{media}", params={"fields": "permalink"}, headers=auth),
            "instagram",
        ).get("permalink")
    except (PublishError, httpx.HTTPError):
        return None


def _tiktok_token(client: httpx.Client, saved: Path) -> str:
    """A fresh access token. TikTok may replace the refresh token, so the newest is kept."""
    configured_token = os.environ["TIKTOK_REFRESH_TOKEN"].strip()
    refresh = configured_token
    # The saved one only counts while the setting it grew from is unchanged.
    if saved.is_file():
        origin, _, latest = saved.read_text(encoding="utf-8").partition("\n")
        if origin == configured_token and latest:
            refresh = latest
    data = _body(
        client.post(
            f"{TIKTOK}/oauth/token/",
            data={
                "client_key": os.environ["TIKTOK_CLIENT_KEY"].strip(),
                "client_secret": os.environ["TIKTOK_CLIENT_SECRET"].strip(),
                "grant_type": "refresh_token",
                "refresh_token": refresh,
            },
        ),
        "tiktok",
    )
    if new := data.get("refresh_token"):
        saved.write_text(f"{configured_token}\n{new}", encoding="utf-8")
    return data["access_token"]


def publish_tiktok(video: Path, saved_token: Path, client: httpx.Client) -> None:
    """Uploads the video to the TikTok inbox, where the account finishes the post."""
    token = _tiktok_token(client, saved_token)
    size = video.stat().st_size
    chunks = max(1, size // CHUNK)
    chunk = size if chunks == 1 else CHUNK
    started = _body(
        client.post(
            f"{TIKTOK}/post/publish/inbox/video/init/",
            json={
                "source_info": {
                    "source": "FILE_UPLOAD",
                    "video_size": size,
                    "chunk_size": chunk,
                    "total_chunk_count": chunks,
                }
            },
            headers={"Authorization": f"Bearer {token}"},
        ),
        "tiktok",
    )["data"]

    with video.open("rb") as file:
        for n in range(chunks):
            first = n * chunk
            part = file.read(chunk if n < chunks - 1 else size - first)
            res = client.put(
                started["upload_url"],
                content=part,
                headers={
                    "Content-Type": "video/mp4",
                    "Content-Range": f"bytes {first}-{first + len(part) - 1}/{size}",
                },
            )
            if res.is_error:
                raise PublishError(f"TikTok's upload failed (HTTP {res.status_code}).")


def publish(
    db_path: Path,
    render_id: int,
    platform: Platform,
    video: Path,
    caption: str,
    data_root: Path,
) -> None:
    """Posts the video and records how it went in `posts`."""
    status, error, url = "done", None, None
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            if platform == "instagram":
                url = publish_instagram(video, caption, client)
            else:
                publish_tiktok(video, data_root / "tiktok_refresh_token", client)
    except PublishError as e:
        status, error = "failed", str(e)
    except Exception:  # staff must see that it failed, whatever it was
        log.warning("Posting video %s to %s failed", render_id, platform, exc_info=True)
        status, error = "failed", f"Couldn't reach {NAMES[platform]}. Try again."
    with closing(db.connect(db_path)) as conn, conn:
        conn.execute(
            "UPDATE posts SET status = ?, error = ?, url = ?, updated_at = ?"
            " WHERE render_id = ? AND platform = ?",
            (status, error, url, db.now(), render_id, platform),
        )
