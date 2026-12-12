import numpy as np
import pytest
from synth import SR, make_reference
from synth import phone_copy as degrade

from app.sync.network import sync_clips

FRAME_S = 1 / 30


def phone_copy(ref, start, length, seed=1, snr_db=10):
    """Two phones in the same crowd each record roughly 10 dB over the noise."""
    return degrade(ref, start, length, seed=seed, snr_db=snr_db)


@pytest.fixture(scope="module")
def night() -> np.ndarray:
    return make_reference(150)


def test_overlapping_clips_share_one_timeline(night: np.ndarray) -> None:
    # A and B overlap, B and C overlap, A and C do not: C is placed through B.
    audio = [
        ("a", phone_copy(night, 5, 60, seed=1)),
        ("b", phone_copy(night, 35, 60, seed=2)),
        ("c", phone_copy(night, 75, 45, seed=3)),
    ]

    result = sync_clips(audio)

    placed = result.placements
    assert {p.status for p in placed.values()} == {"synced"}
    assert len({p.group for p in placed.values()}) == 1
    assert placed["a"].offset_s == pytest.approx(0, abs=FRAME_S)
    assert placed["b"].offset_s == pytest.approx(30, abs=FRAME_S)
    assert placed["c"].offset_s == pytest.approx(70, abs=FRAME_S)
    assert result.conflicts == []


def test_clip_of_another_song_is_left_out(night: np.ndarray) -> None:
    audio = [
        ("a", phone_copy(night, 5, 60, seed=1)),
        ("b", phone_copy(night, 35, 60, seed=2)),
        ("other", phone_copy(make_reference(150, seed=7), 10, 50, seed=4)),
    ]

    result = sync_clips(audio)

    assert result.placements["a"].status == "synced"
    other = result.placements["other"]
    assert other.status == "unsynced"
    assert other.offset_s is None
    assert other.reason


def test_a_lone_clip_is_unsynced(night: np.ndarray) -> None:
    result = sync_clips([("only", phone_copy(night, 5, 40))])

    assert result.placements["only"].status == "unsynced"
    assert result.links == []


def test_a_barely_overlapping_pair_is_not_trusted(night: np.ndarray) -> None:
    # They share 5 s: too little for enough independent windows to agree.
    audio = [
        ("a", phone_copy(night, 10, 30, seed=1)),
        ("b", phone_copy(night, 35, 30, seed=2)),
    ]

    result = sync_clips(audio)

    assert {p.status for p in result.placements.values()} == {"unsynced"}


def test_reference_is_the_best_sounding_clip(night: np.ndarray) -> None:
    clean = night[5 * SR : 65 * SR].copy()
    audio = [("noisy", phone_copy(night, 35, 60, snr_db=0, seed=2)), ("clean", clean)]

    result = sync_clips(audio)

    assert result.references[0] == "clean"
    assert result.placements["clean"].offset_s == pytest.approx(0, abs=FRAME_S)
    assert result.placements["noisy"].offset_s == pytest.approx(30, abs=FRAME_S)


def test_clips_recorded_far_apart_are_not_compared(night: np.ndarray) -> None:
    audio = [
        ("a", phone_copy(night, 5, 60, seed=1)),
        ("b", phone_copy(night, 35, 60, seed=2)),
        ("c", phone_copy(night, 75, 45, seed=3)),
    ]
    two_days = 2 * 24 * 3600.0
    compared: list[int] = []

    result = sync_clips(
        audio,
        progress=lambda done, total: compared.append(total),
        recorded_at={"a": 0.0, "b": 30.0, "c": two_days},
    )

    assert set(compared) == {1}  # only a and b can share a moment
    assert result.placements["b"].status == "synced"
    assert result.placements["c"].status == "unsynced"


def test_a_wrong_phone_clock_does_not_hide_a_real_pair(night: np.ndarray) -> None:
    audio = [
        ("a", phone_copy(night, 5, 60, seed=1)),
        ("b", phone_copy(night, 35, 60, seed=2)),
    ]
    # Two hours out, as a phone writing local time as UTC would be.
    result = sync_clips(audio, recorded_at={"a": 0.0, "b": 2 * 3600.0})

    assert result.placements["b"].status == "synced"
