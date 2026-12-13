from pathlib import Path

import pytest

from app.replay import segments
from app.replay.recognize import Match
from app.replay.segments import find_songs

A, B, C = Match("Band A", "One"), Match("Band B", "Two"), Match("Band B", "Three")


class Truth:
    """A recognizer that knows what plays when. The 'wav' is just the snippet's start."""

    def __init__(self, songs, unknown=()):
        self.songs, self.unknown, self.asked = songs, unknown, 0

    def recognize(self, wav: bytes) -> Match | None:
        self.asked += 1
        centre = float(wav.decode()) + segments.SNIPPET_SECONDS / 2
        if any(a <= centre < b for a, b in self.unknown):
            return None
        return next(m for a, b, m in self.songs if a <= centre < b)


@pytest.fixture(autouse=True)
def fake_snippet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        segments, "snippet", lambda path, start, seconds=0: f"{start}".encode()
    )


def source_at(t: float) -> tuple[Path, float] | None:
    return Path("clip.wav"), t


def test_without_a_recognizer_the_span_is_one_song_staff_names() -> None:
    found = find_songs((10.0, 500.0), source_at, None)

    assert [(f.start, f.end, f.source) for f in found] == [(10.0, 500.0, "unknown")]


def test_songs_are_found_in_order_with_edges_near_the_truth() -> None:
    truth = Truth([(0, 100, A), (100, 200, B), (200, 400, C)])

    found = find_songs((0.0, 300.0), source_at, truth)

    assert [(f.artist, f.title) for f in found] == [
        ("Band A", "One"),
        ("Band B", "Two"),
        ("Band B", "Three"),
    ]
    assert found[0].start == 0.0 and found[-1].end == 300.0
    # Each edge is narrowed from a 33 s doubt to under 9 s.
    assert abs(found[0].end - 100) < 9
    assert abs(found[1].end - 200) < 9
    assert found[0].end == found[1].start


def test_one_wrong_answer_inside_a_song_does_not_split_it() -> None:
    truth = Truth([(0, 400, A)])
    real = truth.recognize
    calls = iter(range(100))
    # The third lookup mishears one other song.
    truth.recognize = lambda wav: B if next(calls) == 2 else real(wav)

    found = find_songs((0.0, 300.0), source_at, truth)

    assert [(f.artist, f.title) for f in found] == [("Band A", "One")]


def test_a_stretch_nobody_recognises_is_kept_as_unknown() -> None:
    truth = Truth([(0, 400, A)], unknown=[(100, 250)])

    found = find_songs((0.0, 400.0), source_at, truth)

    assert [f.source for f in found] == ["recognized", "unknown", "recognized"]
    assert found[1].artist is None and found[1].title is None


def test_a_gap_in_the_footage_is_not_sent_for_recognition() -> None:
    truth = Truth([(0, 400, A)])

    def covered(t: float) -> tuple[Path, float] | None:
        return None if 100 <= t < 250 else (Path("clip.wav"), t)

    found = find_songs((0.0, 400.0), covered, truth)

    assert truth.asked < 10
    assert any(f.source == "unknown" for f in found)


def test_a_song_whose_artist_is_not_named_is_still_a_recognised_song() -> None:
    truth = Truth([(0, 400, Match("", "Never Gonna Give You Up"))])

    found = find_songs((0.0, 100.0), source_at, truth)

    assert [(f.artist, f.title, f.source) for f in found] == [
        (None, "Never Gonna Give You Up", "recognized")
    ]


def test_a_group_the_service_names_differently_each_time_is_one_song() -> None:
    # Three snippets, three different answers: heard once each, so no song of its own.
    answers = iter([A, B, C])
    truth = Truth([(0, 400, A)])
    truth.recognize = lambda wav: next(answers)

    found = find_songs((0.0, 120.0), source_at, truth)

    assert len(found) == 1
    assert (found[0].start, found[0].end) == (0.0, 120.0)


def test_a_short_intro_heard_once_goes_to_the_song_after_it() -> None:
    truth = Truth([(0, 20, A), (20, 400, B)])

    found = find_songs((0.0, 170.0), source_at, truth)

    assert [(f.artist, f.title, f.start, f.end) for f in found] == [
        ("Band B", "Two", 0.0, 170.0)
    ]


def test_two_songs_each_heard_twice_stay_two_songs() -> None:
    truth = Truth([(0, 100, A), (100, 400, B)])

    found = find_songs((0.0, 200.0), source_at, truth)

    assert [(f.artist, f.title) for f in found] == [
        ("Band A", "One"),
        ("Band B", "Two"),
    ]
