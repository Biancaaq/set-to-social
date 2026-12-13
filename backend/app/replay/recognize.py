"""Names the song in a stretch of audio, so the replay can list artists and songs.

Shazam has no public API, so recognition goes through a service that does: ACRCloud
(SETTOSOCIAL_ACRCLOUD_HOST, _ACCESS_KEY and _ACCESS_SECRET). Without them nothing is
sent anywhere and staff types the lineup in by hand. A few seconds of a clip's audio
leave the server for each lookup, which is why it is off until someone sets the keys.
"""

import base64
import hashlib
import hmac
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx

from app.compress import find_ffmpeg

SNIPPET_SECONDS = 12.0


class RecognizerError(RuntimeError):
    """The service could not be asked, or refused. Not the same as 'no match'."""


@dataclass(frozen=True)
class Match:
    artist: str  # empty when the service didn't name a real artist
    title: str

    @property
    def key(self) -> tuple[str, str]:
        """What makes two matches the same song, whatever the capitalisation."""
        return (self.artist.casefold().strip(), self.title.casefold().strip())


class Recognizer(Protocol):
    def recognize(self, wav: bytes) -> Match | None: ...


def snippet(path: Path, start_s: float, seconds: float = SNIPPET_SECONDS) -> bytes:
    """`seconds` of the file's audio from `start_s`, as a mono 44.1 kHz WAV."""
    ffmpeg = os.environ.get("FFMPEG_BIN") or find_ffmpeg()
    if ffmpeg is None:
        raise RecognizerError("ffmpeg is not installed, so audio can't be read.")
    cmd = [
        ffmpeg, "-v", "error", "-nostdin",
        "-ss", f"{max(start_s, 0.0):.3f}", "-t", f"{seconds:.3f}",
        "-i", str(path), "-map", "0:a:0", "-vn",
        "-ac", "1", "-ar", "44100", "-f", "wav", "pipe:1",
    ]  # fmt: skip
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0 or len(proc.stdout) < 1000:
        raise RecognizerError(f"No audio to read in {path.name} at {start_s:.0f} s.")
    return proc.stdout


# ACRCloud answers with a status code. These two mean "heard it, don't know it".
ACR_NO_MATCH = {1001, 2004}


class ACRCloud:
    """https://docs.acrcloud.com: a signed request with a short audio sample."""

    def __init__(
        self,
        host: str,
        access_key: str,
        access_secret: str,
        client: httpx.Client | None = None,
    ) -> None:
        self.host, self.key, self.secret = host, access_key, access_secret
        self.client = client or httpx.Client(timeout=30)

    def recognize(self, wav: bytes) -> Match | None:
        stamp = str(int(time.time()))
        signed = f"POST\n/v1/identify\n{self.key}\naudio\n1\n{stamp}"
        signature = base64.b64encode(
            hmac.new(self.secret.encode(), signed.encode(), hashlib.sha1).digest()
        ).decode()
        try:
            res = self.client.post(
                f"https://{self.host}/v1/identify",
                data={
                    "access_key": self.key,
                    "data_type": "audio",
                    "signature_version": "1",
                    "signature": signature,
                    "timestamp": stamp,
                    "sample_bytes": str(len(wav)),
                },
                files={"sample": ("snippet.wav", wav, "audio/wav")},
            )
            body = res.json()
        except (httpx.HTTPError, ValueError) as e:
            raise RecognizerError("The recognition service didn't answer.") from e
        status = body.get("status") or {}
        code = status.get("code")
        if code in ACR_NO_MATCH:
            return None
        if code != 0:
            raise RecognizerError(
                f"The recognition service refused the request: {status.get('msg', res.status_code)}"
            )
        # Exact recordings come under "music"; with the cover-song engine on, tunes
        # that only resemble a song come under "humming". An exact match wins.
        metadata = body.get("metadata") or {}
        for kind in ("music", "humming"):
            for song in metadata.get(kind) or []:
                artists = song.get("artists") or []
                name = str((artists[0].get("name") if artists else "") or "").strip()
                if song.get("title"):
                    return Match(artist=name, title=str(song["title"]))
        return None


def from_env() -> Recognizer | None:
    """ACRCloud when it is set up, else none: staff names the songs."""
    host, key, secret = (
        os.environ.get(f"SETTOSOCIAL_ACRCLOUD_{name}", "").strip()
        for name in ("HOST", "ACCESS_KEY", "ACCESS_SECRET")
    )
    if host and key and secret:
        return ACRCloud(host, key, secret)
    return None
