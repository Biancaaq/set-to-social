from pathlib import Path

import pytest
from synth import make_reference, phone_copy, write_wav

from app.compress import find_ffmpeg
from app.pipeline import sync

pytestmark = pytest.mark.skipif(find_ffmpeg() is None, reason="no ffmpeg")

FRAME_S = 1 / 30


def test_clips_are_placed_by_their_sound(tmp_path: Path) -> None:
    night = make_reference(120)
    music = tmp_path / "music.wav"
    write_wav(music, night)
    later = tmp_path / "later.wav"
    write_wav(later, phone_copy(night, 40, 30, seed=1, snr_db=10))
    stranger = tmp_path / "stranger.wav"
    write_wav(stranger, phone_copy(make_reference(60, seed=9), 5, 30, snr_db=10))

    placed, left_out = sync.sync_clips(music, [later, stranger])

    assert placed.offset == pytest.approx(40, abs=FRAME_S)
    assert placed.confidence >= 0.6  # the planner's threshold
    assert left_out.confidence == 0.0  # so the planner never uses it


def test_a_file_with_no_readable_sound_is_left_out(tmp_path: Path) -> None:
    music = tmp_path / "music.wav"
    write_wav(music, make_reference(60))
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")

    assert sync.sync_clips(music, [broken])[0].confidence == 0.0
