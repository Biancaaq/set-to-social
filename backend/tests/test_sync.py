import shutil
import subprocess
import wave

import numpy as np
import pytest
from synth import SR, make_reference, phone_copy

from app.compress import find_ffmpeg
from app.sync import (
    Reference,
    SyncConfig,
    SyncResult,
    effective_offset,
    load_audio,
    sync_clip,
)

FRAME_S = 1 / 30


@pytest.fixture(scope="module")
def reference() -> Reference:
    return Reference(make_reference(300))


def clean_cut(ref: Reference, start_s: float, length_s: float) -> np.ndarray:
    a = int(start_s * SR)
    return ref.samples[a : a + int(length_s * SR)].copy()


def test_clean_copy_is_placed_exactly(reference: Reference) -> None:
    result = sync_clip(reference, clean_cut(reference, 123.4, 30))

    assert result.status == "synced"
    assert result.offset_s == pytest.approx(123.4, abs=0.001)
    assert result.confidence > 0.9
    assert result.drift_ppm == pytest.approx(0, abs=5)


@pytest.mark.parametrize("start", [3.0, 120.25, 270.0])
def test_noisy_phone_copy_is_within_a_frame(reference: Reference, start: float) -> None:
    clip = phone_copy(reference.samples, start, 40, snr_db=3, seed=int(start))

    result = sync_clip(reference, clip)

    assert result.status == "synced"
    assert result.offset_s is not None
    assert abs(result.offset_s - start) < FRAME_S


def test_clock_drift_is_reported(reference: Reference) -> None:
    clip = phone_copy(reference.samples, 100, 40, snr_db=10, drift_ppm=30)

    result = sync_clip(reference, clip)

    assert result.status == "synced"
    assert result.drift_ppm == pytest.approx(30, abs=40)
    assert abs(result.offset_s - 100) < FRAME_S


def test_excess_drift_is_never_silently_placed(reference: Reference) -> None:
    clip = phone_copy(reference.samples, 100, 60, snr_db=10, drift_ppm=1500)

    result = sync_clip(reference, clip)

    assert result.status == "unsynced"
    assert result.offset_s is None
    assert result.reason


@pytest.mark.parametrize("kind", ["noise", "silence", "other_song"])
def test_clips_that_do_not_match_are_unsynced(reference: Reference, kind: str) -> None:
    rng = np.random.default_rng(3)
    clips = {
        "noise": rng.normal(size=30 * SR).astype(np.float32),
        "silence": np.zeros(30 * SR, dtype=np.float32),
        "other_song": phone_copy(make_reference(60, seed=9), 5, 30),
    }

    result = sync_clip(reference, clips[kind])

    assert result.status == "unsynced"
    assert result.offset_s is None
    assert result.confidence < 0.5


def test_clip_running_past_the_reference_is_unsynced(reference: Reference) -> None:
    clip = phone_copy(
        make_reference(400), 280, 40
    )  # last 20 s do not exist in reference

    result = sync_clip(reference, clip)

    assert result.status == "unsynced"


def test_too_short_clip_is_unsynced(reference: Reference) -> None:
    result = sync_clip(reference, clean_cut(reference, 50, 3))

    assert result.status == "unsynced"
    assert "short" in (result.reason or "")


def test_search_window_limits_where_a_clip_can_land(reference: Reference) -> None:
    clip = clean_cut(reference, 200, 20)

    inside = sync_clip(reference, clip, search_s=(190, 210))
    outside = sync_clip(reference, clip, search_s=(10, 100))

    assert inside.status == "synced"
    assert inside.offset_s == pytest.approx(200, abs=0.001)
    assert outside.status == "unsynced"


def test_nudge_is_added_and_limited_to_200_ms() -> None:
    synced = SyncResult(status="synced", confidence=1.0, offset_s=10.0)

    assert effective_offset(synced, 0) == 10.0
    assert effective_offset(synced, -150) == pytest.approx(9.85)
    assert effective_offset(synced, 200) == pytest.approx(10.2)
    with pytest.raises(ValueError, match="200"):
        effective_offset(synced, 201)
    with pytest.raises(ValueError, match="not synced"):
        effective_offset(SyncResult(status="unsynced", confidence=0.0))


# --- the real file path: MP4 with AAC audio, decoded through ffmpeg ---

FFMPEG = find_ffmpeg()
needs_ffmpeg = pytest.mark.skipif(FFMPEG is None, reason="no ffmpeg")


def write_wav(path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


@needs_ffmpeg
def test_mp4_with_aac_audio_keeps_its_timing(reference: Reference, tmp_path) -> None:
    """AAC adds encoder delay; decoding must not shift the clip against the reference."""
    start = 77.0
    wav = tmp_path / "clip.wav"
    mp4 = tmp_path / "clip.mp4"
    write_wav(wav, phone_copy(reference.samples, start, 30, snr_db=10))
    subprocess.run(
        [
            FFMPEG, "-v", "error", "-y",
            "-f", "lavfi", "-i", "color=c=black:s=320x240:r=30:d=30",
            "-i", str(wav),
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "96k", "-shortest",
            str(mp4),
        ],
        check=True,
    )  # fmt: skip

    samples = load_audio(mp4)
    result = sync_clip(reference, samples)

    assert samples.size == pytest.approx(30 * SR, abs=0.1 * SR)
    assert result.status == "synced"
    assert abs(result.offset_s - start) < FRAME_S


@needs_ffmpeg
def test_file_without_audio_is_a_clear_error(tmp_path) -> None:
    from app.sync import AudioDecodeError

    mp4 = tmp_path / "silent.mp4"
    subprocess.run(
        [
            FFMPEG,
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=black:d=1",
            str(mp4),
        ],
        check=True,
    )

    with pytest.raises(AudioDecodeError):
        load_audio(mp4)


def test_missing_ffmpeg_is_a_clear_error(monkeypatch, tmp_path) -> None:
    from app.sync import AudioDecodeError

    monkeypatch.delenv("FFMPEG_BIN", raising=False)
    monkeypatch.delenv("SETTOSOCIAL_FFMPEG", raising=False)
    monkeypatch.setattr(shutil, "which", lambda *_args, **_kwargs: None)

    with pytest.raises(AudioDecodeError, match="ffmpeg not found"):
        load_audio(tmp_path / "x.mp4")


def test_config_is_overridable() -> None:
    assert SyncConfig(min_confidence=0.8).min_confidence == 0.8
