"""ACRCloud File Scanning transport and result normalization."""

import math
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

import httpx

from app.compress import find_ffmpeg

REGIONS = {"eu-west-1", "us-west-2", "ap-southeast-1"}


@dataclass(frozen=True)
class Scanning:
    token: str
    region: str
    recorded: str
    linein: str | None
    minimum_score: float

    @classmethod
    def configured(cls):
        token = os.environ.get("SETTOSOCIAL_ACR_TOKEN")
        region = os.environ.get("SETTOSOCIAL_ACR_REGION", "eu-west-1")
        recorded = os.environ.get("SETTOSOCIAL_ACR_RECORDED_CONTAINER", "")
        linein = os.environ.get("SETTOSOCIAL_ACR_LINEIN_CONTAINER") or None
        if not token or region not in REGIONS or not recorded.isdecimal():
            return None
        if linein and not linein.isdecimal():
            return None
        score = float(os.environ.get("SETTOSOCIAL_ACR_MIN_SCORE", "80"))
        if not 0 <= score <= 100:
            raise ValueError("SETTOSOCIAL_ACR_MIN_SCORE must be between 0 and 100")
        return cls(token, region, recorded, linein, score)

    def request(self, method, region, container, suffix="", **kwargs):
        response = httpx.request(
            method,
            f"https://api-{region}.acrcloud.com/api/fs-containers/{container}/files{suffix}",
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/json",
            },
            timeout=60,
            **kwargs,
        )
        response.raise_for_status()
        return response.json()["data"]

    def submit(self, region: str, container: str, path: Path) -> str:
        if path.suffix == ".audio":
            # The stored reference can be a multi-hour uncompressed recording.
            # Encode a temporary copy under the File Scanning size limit.
            ffmpeg = find_ffmpeg()
            if ffmpeg is None:
                raise OSError("FFmpeg is required for soundboard recognition")
            with TemporaryDirectory() as work:
                encoded = Path(work) / f"reference-{path.stem}.mp3"
                try:
                    subprocess.run(
                        [
                            ffmpeg,
                            "-nostdin",
                            "-loglevel",
                            "error",
                            "-i",
                            str(path),
                            "-vn",
                            "-ac",
                            "1",
                            "-b:a",
                            "96k",
                            str(encoded),
                        ],
                        check=True,
                        capture_output=True,
                        timeout=300,
                    )
                except subprocess.SubprocessError as error:
                    raise OSError(
                        "Could not encode the soundboard recording"
                    ) from error
                return self.upload(region, container, encoded, encoded.name)
        return self.upload(region, container, path, f"{path.parent.name}.wav")

    def upload(self, region: str, container: str, path: Path, filename: str) -> str:
        if path.stat().st_size >= 500_000_000:
            raise ValueError("File exceeds the ACRCloud direct upload size limit")
        with path.open("rb") as audio:
            result = self.request(
                "POST",
                region,
                container,
                data={"data_type": "audio"},
                files={"file": (filename, audio, "application/octet-stream")},
            )
        return str(result["id"])

    def result(self, region: str, container: str, remote_id: str):
        result = self.request("GET", region, container, "/" + quote(remote_id, safe=""))
        if isinstance(result, list):
            result = next(row for row in result if row["id"] == remote_id)
        state = int(result["state"])
        if state == 0:
            return None
        if state == -1:
            return []
        if state != 1:
            raise ValueError("ACRCloud could not scan this file")
        return parse_matches(
            result.get("results", {}).get("music", []), self.minimum_score
        )


def names(items):
    return sorted(
        {item["name"].strip() for item in items if item.get("name", "").strip()}
    )


def parse_matches(entries, minimum_score):
    matches = []
    for entry in entries:
        track = entry.get("result") or {}
        try:
            score = float(track["score"])
            start = float(entry["offset"])
            end = start + float(entry["played_duration"])
        except (KeyError, TypeError, ValueError):
            continue
        if not all(map(math.isfinite, (start, end, score))) or end <= max(start, 0):
            continue
        if score < minimum_score or not track.get("title"):
            continue
        matches.append(
            {
                "track_id": (track.get("external_ids") or {}).get("isrc")
                or track.get("acrid"),
                "title": track["title"],
                "artists": names(track.get("artists") or []),
                "genres": names(track.get("genres") or []),
                "score": score,
                "start": max(0, start),
                "end": end,
            }
        )
    return matches
