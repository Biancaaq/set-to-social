"""Decode any media file (MP4, M4A, WAV, ...) to mono float32 samples with ffmpeg."""

import os
import subprocess
from pathlib import Path

import numpy as np

from app.compress import find_ffmpeg

SAMPLE_RATE = 16_000


class AudioDecodeError(RuntimeError):
    """The file could not be decoded to audio."""


def _ffmpeg() -> str:
    # find_ffmpeg also honours SETTOSOCIAL_FFMPEG and reads the up-to-date Windows PATH.
    path = os.environ.get("FFMPEG_BIN") or find_ffmpeg()
    if path is None:
        raise AudioDecodeError(
            "ffmpeg not found. Install it, or set SETTOSOCIAL_FFMPEG to its full path."
        )
    return path


def load_audio(path: str | Path, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Return the first audio stream as mono float32 in [-1, 1] at `sample_rate`.

    Sample 0 is the start of the audio stream. Audio time is the clock for sync,
    so nothing here depends on video frames (spec II-3).
    """
    cmd = [
        _ffmpeg(),
        "-v", "error",
        "-nostdin",
        "-i", str(path),
        "-map", "0:a:0",
        "-vn",
        "-ac", "1",
        "-ar", str(sample_rate),
        "-f", "f32le",
        "pipe:1",
    ]  # fmt: skip
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if proc.returncode != 0:
        detail = proc.stderr.decode(errors="replace").strip()
        raise AudioDecodeError(f"ffmpeg could not decode {path}: {detail}")
    samples = np.frombuffer(proc.stdout, dtype=np.float32)
    if samples.size == 0:
        raise AudioDecodeError(f"{path} has no audio")
    return samples.copy()
