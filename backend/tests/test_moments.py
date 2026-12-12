import itertools

import pytest

from app.pipeline.models import ManualMoment
from app.pipeline.moments import MAX_LENGTH_S, MIN_LENGTH_S, find_moments
from tests.builders import make_analysis, make_clip, make_event, make_music, song


def setup(clips, music=None, setlist=(), marked=(), scores=None):
    event = make_event(clips, setlist=setlist, marked=marked)
    analyses = {c.id: make_analysis(c, scores) for c in clips}
    return event, music or make_music(), analyses


def crowd(n=3, start=0.0, end=120.0):
    return [make_clip(f"c{i}", f"p{i}", start, end) for i in range(n)]


def test_moments_are_whole_bars_of_the_right_length():
    event, music, analyses = setup(crowd())
    moments = find_moments(event, music, analyses, count=3)
    assert len(moments) == 3
    for m in moments:
        assert m.start in music.downbeats
        assert m.end in music.downbeats
        assert MIN_LENGTH_S - 1e-6 <= m.end - m.start <= MAX_LENGTH_S + 1e-6
    assert [m.score for m in moments] == sorted(
        (m.score for m in moments), reverse=True
    )


def test_moments_do_not_overlap():
    event, music, analyses = setup(crowd())
    moments = find_moments(event, music, analyses, count=3)
    spans = sorted((m.start, m.end) for m in moments)
    assert all(a[1] <= b[0] + 1e-6 for a, b in itertools.pairwise(spans))


def test_count_limits_the_result():
    event, music, analyses = setup(crowd())
    assert len(find_moments(event, music, analyses, count=1)) == 1


def test_needs_two_different_people_everywhere():
    clips = [
        make_clip("a", "p1", 0, 120),
        make_clip("b", "p2", 0, 50),
        make_clip("c", "p2", 40, 60),  # same person, a second camera: still one person
        make_clip("d", "p3", 80, 120),
    ]
    event, music, analyses = setup(clips)
    moments = find_moments(event, music, analyses, count=10)
    assert moments
    for m in moments:
        assert (
            m.end <= 60 + 1e-6 or m.start >= 80 - 1e-6
        )  # nothing across the 60-80 s gap


def test_one_person_with_two_cameras_is_not_enough():
    clips = [make_clip("a", "p1", 0, 120), make_clip("b", "p1", 0, 120)]
    event, music, analyses = setup(clips)
    assert find_moments(event, music, analyses) == []


def test_untrusted_clips_do_not_count():
    clips = [
        make_clip("a", "p1", 0, 120),
        make_clip("b", "p2", 0, 120, confidence=0.59),
    ]
    event, music, analyses = setup(clips)
    assert find_moments(event, music, analyses) == []


def test_coverage_includes_nudge_and_rate():
    # b is nudged 20 s later and runs 10% slow: it covers 30-132 s only
    clips = [
        make_clip("a", "p1", 0, 120),
        make_clip("b", "p2", 10, 100, nudge=20.0, rate=1.1),
    ]
    event, music, analyses = setup(clips)
    assert clips[1].timeline_start == pytest.approx(30)
    for m in find_moments(event, music, analyses, count=5):
        assert m.start >= clips[1].timeline_start - 1e-6
        assert m.end <= clips[1].timeline_end + 1e-6


def test_moment_stays_inside_one_song():
    setlist = [song("A", "One", 0, 60), song("B", "Two", 60)]
    event, music, analyses = setup(crowd(), setlist=setlist)
    moments = find_moments(event, music, analyses, count=6)
    assert moments
    for m in moments:
        assert (m.end <= 60 + 1e-6) or (m.start >= 60 - 1e-6)
        assert m.song == ("One" if m.end <= 60 + 1e-6 else "Two")


def test_nothing_between_songs():
    setlist = [song("A", "One", 0, 40), song("B", "Two", 70, 120)]
    event, music, analyses = setup(crowd(), setlist=setlist)
    for m in find_moments(event, music, analyses, count=6):
        assert m.end <= 40 + 1e-6 or m.start >= 70 - 1e-6


def test_drop_shortly_after_the_start_wins():
    music = make_music(
        bars=64, drops=[16], energy=lambda bar: 0.9 if bar >= 16 else 0.4
    )
    event, _, analyses = setup(crowd(), music)
    best = find_moments(event, music, analyses, count=1)[0]
    assert best.drop == pytest.approx(music.drops[0].time)
    assert best.drop in music.downbeats
    bars_before = (best.drop - best.start) / 2.0
    assert 2 <= bars_before <= 4


def test_more_people_ranks_higher():
    clips = [make_clip("a", "p1", 0, 120), make_clip("b", "p2", 0, 120)]
    clips += [make_clip(f"x{i}", f"q{i}", 60, 90) for i in range(4)]
    event, music, analyses = setup(clips)
    best = find_moments(event, music, analyses, count=1)[0]
    assert best.start >= 60 - 1e-6 and best.end <= 90 + 1e-6
    assert len(best.contributors) == 6


def test_unusable_footage_is_not_a_moment():
    clips = crowd(2)
    event = make_event(clips)
    black = {"sharpness": 0.9, "exposure": 0.0}
    analyses = {
        "c0": make_analysis(
            clips[0], per_window=lambda i: black if 30 <= i < 70 else None
        ),
        "c1": make_analysis(
            clips[1], per_window=lambda i: black if 30 <= i < 70 else {"sharpness": 0.8}
        ),
    }
    for m in find_moments(event, make_music(), analyses, count=10):
        assert m.end <= 30 + 1e-6 or m.start >= 70 - 1e-6


def test_staff_marked_moment_goes_first_with_its_mood():
    marks = [ManualMoment(time=100.0, mood="calm")]
    music = make_music(
        bars=64, drops=[16], energy=lambda bar: 0.9 if bar >= 16 else 0.4
    )
    event, _, analyses = setup(crowd(), music, marked=marks)
    moments = find_moments(event, music, analyses, count=3)
    first = moments[0]
    assert first.start <= 100.0 <= first.end
    assert first.mood == "calm"
    assert "marked by staff" in first.reasons
    assert all(
        m.end <= first.start + 1e-6 or m.start >= first.end - 1e-6 for m in moments[1:]
    )


def test_mood_from_tempo_and_loudness():
    fast = make_music(bpm=128, energy=0.9, bars=64)
    slow = make_music(bpm=70, energy=0.2, bars=64)
    event, _, analyses = setup(crowd())
    assert find_moments(event, fast, analyses, count=1)[0].mood == "energetic"
    assert find_moments(event, slow, analyses, count=1)[0].mood == "calm"


def test_clips_without_scores_are_ignored():
    clips = crowd(2)
    event = make_event(clips)
    analyses = {"c0": make_analysis(clips[0])}
    assert find_moments(event, make_music(), analyses) == []


def test_deterministic():
    event, music, analyses = setup(crowd(4))
    assert find_moments(event, music, analyses) == find_moments(event, music, analyses)


def black_clip(cid, who, start=0.0, end=120.0):
    clip = make_clip(cid, who, start, end)
    return clip, make_analysis(clip, {"sharpness": 0.9, "exposure": 0.0})


def test_unusable_cameras_are_not_people():
    clips = [make_clip("a", "p1", 0, 120), make_clip("b", "p2", 0, 120)]
    dark, dark_analysis = black_clip("c", "p3")
    event = make_event([*clips, dark])
    analyses = {c.id: make_analysis(c) for c in clips} | {"c": dark_analysis}
    moments = find_moments(event, make_music(), analyses, count=3)
    assert moments
    for m in moments:
        assert m.contributors == ["p1", "p2"]
        assert "2 people filming" in m.reasons[0]
    # with the second usable person gone, only a black camera is left: no moment
    event = make_event([clips[0], dark])
    analyses = {"a": make_analysis(clips[0]), "c": dark_analysis}
    assert find_moments(event, make_music(), analyses) == []


def test_tempo_is_that_of_the_moment_not_the_whole_file():
    from app.pipeline.models import MusicAnalysis

    slow = [i * 1.0 for i in range(60)]  # 60 BPM for the first minute
    fast = [60 + i * 0.4 for i in range(300)]  # then 150 BPM for two minutes
    beats = slow + fast
    music = MusicAnalysis(
        duration=180.0,
        tempo=150.0,  # the median over the whole file
        beats=beats,
        downbeats=beats[::4],
        energy=[0.3 if t < 60 else 0.5 for t in beats],
        drops=[],
    )
    event, _, analyses = setup(crowd(), music)
    for m in find_moments(event, music, analyses, count=8):
        if m.end <= 60:
            assert m.mood == "calm"
