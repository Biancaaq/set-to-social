import numpy as np
import pytest

from app.pipeline.effects import (
    FLASH_GAP,
    FLASHING,
    INTROS,
    SHAPE,
    SHUTTER_HOLD,
    Accent,
    apply_accent,
    grade,
    make_title,
    space_flashes,
)


@pytest.fixture
def picture() -> np.ndarray:
    return np.random.default_rng(1).integers(0, 256, (192, 108, 3), np.uint8)


@pytest.mark.parametrize("kind", SHAPE)
def test_effects_peak_on_the_beat_and_leave_other_frames_alone(kind, picture) -> None:
    accent = Accent(20, kind, *SHAPE[kind])
    strengths = [accent.strength(f) for f in range(41)]
    assert strengths[20] == 1 == max(strengths)
    active = [f for f, s in enumerate(strengths) if s > 0]
    assert active == list(range(20 - accent.before, 20 + accent.after + 1))
    original = picture.copy()
    on_beat = apply_accent(picture, accent, 20)
    assert on_beat.shape == picture.shape and on_beat.dtype == np.uint8
    assert not np.array_equal(on_beat, picture)
    assert apply_accent(picture, accent, 5) is picture
    assert apply_accent(picture, accent, 20, intensity=0) is picture
    assert np.array_equal(picture, original)


def test_no_two_flashes_are_too_close() -> None:
    kinds = ["burn", "flash", "invert", "dip", "smear"]
    accents = [
        Accent(f, kinds[i % 5], 2, 5, on_cut=i % 3 == 0)
        for i, f in enumerate(range(0, 300, 5))
    ]
    lit = [a.frame for a in space_flashes(accents) if a.kind in FLASHING]
    assert lit and np.diff(lit).min() >= FLASH_GAP
    assert max(sum(f <= x < f + 30 for x in lit) for f in range(300)) <= 3


def test_a_cut_keeps_its_flash_and_the_pulse_before_it_is_calmed() -> None:
    pulse, cut = Accent(10, "burn", 2, 6, on_cut=False), Accent(16, "flash", 2, 6)
    assert [a.kind for a in space_flashes([pulse, cut])] == ["smear", "flash"]


def test_openings_end_on_the_untouched_picture(picture) -> None:
    for intro in INTROS.values():
        assert np.array_equal(intro(picture, 60), picture)
    assert np.array_equal(INTROS["shutter"](picture, 0), picture)  # the thumbnail
    assert INTROS["shutter"](picture, SHUTTER_HOLD).mean() < picture.mean() / 4


def test_looks(picture) -> None:
    assert grade(picture, "none") is picture
    mono = grade(picture, "mono").astype(int)
    assert np.abs(mono.max(axis=2) - mono.min(axis=2)).max() <= 1


@pytest.mark.parametrize(
    "text", ["Untold", "The best thing you missed this summer", "W" * 60]
)
def test_titles_fit_the_frame(text) -> None:
    title = make_title(text, 120, 800, 0.5, 1080, 1920)
    frame = np.zeros((1920, 1080, 3), np.uint8)
    title.draw(frame, 1.0)
    rows, columns = np.nonzero(frame.max(axis=2) > 128)
    assert columns.min() > 60 and columns.max() < 1020
    assert abs(rows.mean() - 960) < 60


def test_a_blank_title_is_no_title() -> None:
    assert make_title("  ", 120, 800, 0.5, 1080, 1920) is None
