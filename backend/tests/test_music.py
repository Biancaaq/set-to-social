import time

import numpy as np
import pytest
import soundfile as sf

from app.pipeline.music import analyze_music
from tests.synth_audio import (
    BREAK,
    BUILD,
    DROP,
    GAP,
    INTRO,
    SR,
    make_track,
    make_wandering,
)

BEAT_TOLERANCE = 0.035
SONG = [(INTRO, 8), (BUILD, 8), (DROP, 16), (BREAK, 8), (BUILD, 8), (DROP, 16)]
DROP_BARS = [16, 48]


def analyze(tmp_path, bpm, sections, offset=0.0, seed=0):
    audio, _ = make_track(bpm, sections, offset=offset, seed=seed)
    path = tmp_path / "track.wav"
    sf.write(path, audio, SR)
    return analyze_music(path)


def bar_time(bpm, offset, bar):
    return offset + bar * 240.0 / bpm


def check_grid(result, bpm, offset):
    beats = np.array(result.beats)
    truth = (
        offset + np.arange(0, int((result.duration - offset) * bpm / 60)) * 60.0 / bpm
    )
    truth = truth[(truth >= 0) & (truth < beats[-1])]
    errors = np.array([np.min(np.abs(beats - t)) for t in truth])
    assert np.mean(errors <= BEAT_TOLERANCE) >= 0.97
    assert errors.max() <= 2 * BEAT_TOLERANCE
    # no doubled or missing beats: spacing stays within a few ms of the true period
    assert np.abs(np.diff(beats) - 60.0 / bpm).max() < 0.02
    assert result.tempo == pytest.approx(bpm, rel=0.01)


def check_downbeats(result, bpm, offset):
    downbeats = np.array(result.downbeats)
    assert set(result.downbeats) <= set(result.beats)
    bar = 240.0 / bpm
    phase = (downbeats - offset) / bar
    assert np.abs(phase - np.round(phase)).max() < BEAT_TOLERANCE / bar


@pytest.mark.parametrize(("bpm", "offset"), [(128, 0.3), (100, 0.0), (140, 0.17)])
def test_song_with_two_drops(tmp_path, bpm, offset):
    result = analyze(tmp_path, bpm, SONG, offset)
    check_grid(result, bpm, offset)
    check_downbeats(result, bpm, offset)
    assert len(result.drops) == 2
    for drop, bar in zip(result.drops, DROP_BARS, strict=True):
        assert drop.time in result.downbeats
        assert drop.time == pytest.approx(
            bar_time(bpm, offset, bar), abs=BEAT_TOLERANCE
        )
        assert 0.3 < drop.strength <= 1
        assert drop.reason
    assert len(result.energy) == len(result.beats)
    assert all(0 <= e <= 1 for e in result.energy)


def test_energy_follows_the_song(tmp_path):
    result = analyze(tmp_path, 128, SONG)
    energy = np.array(result.energy)
    bar = lambda a, b: energy[a * 4 : b * 4].mean()
    assert bar(20, 30) > bar(10, 14) + 0.3


def test_steady_track_has_no_drops(tmp_path):
    result = analyze(tmp_path, 128, [(DROP, 48)], offset=0.2, seed=3)
    check_grid(result, 128, 0.2)
    assert result.drops == []


def test_start_out_of_silence_is_not_a_drop(tmp_path):
    audio, _ = make_track(128, [(DROP, 40)], offset=0.0, seed=4)
    audio[: 12 * SR // 2] = np.random.default_rng(1).normal(0, 0.0003, 6 * SR)
    path = tmp_path / "silence.wav"
    sf.write(path, audio, SR)
    assert analyze_music(path).drops == []


def test_one_bar_gap_is_not_a_drop(tmp_path):
    sections = [(DROP, 20), (GAP, 1), (DROP, 20)]
    result = analyze(tmp_path, 128, sections, seed=5)
    check_grid(result, 128, 0.0)
    assert result.drops == []


def test_grid_runs_through_a_drumless_break(tmp_path):
    sections = [(DROP, 12), (BREAK, 12), (DROP, 12)]
    result = analyze(tmp_path, 124, sections, offset=0.1, seed=6)
    check_grid(result, 124, 0.1)
    check_downbeats(result, 124, 0.1)
    assert [d.time for d in result.drops] == [
        pytest.approx(bar_time(124, 0.1, 24), abs=BEAT_TOLERANCE)
    ]


def test_tempo_change_is_followed(tmp_path):
    slow, _ = make_track(120, [(DROP, 8)], seed=1)
    fast, _ = make_track(126, [(DROP, 8)], seed=2)
    audio = np.concatenate([slow[: int(16 * SR)], fast])
    path = tmp_path / "change.wav"
    sf.write(path, audio, SR)
    beats = np.array(analyze_music(path).beats)
    truth = np.concatenate(
        [np.arange(0, 16, 0.5), 16 + np.arange(0, 8 * 4 * 60 / 126, 60 / 126)]
    )
    truth = truth[truth < beats[-1] - 1]
    errors = np.array([np.min(np.abs(beats - t)) for t in truth])
    assert np.mean(errors <= BEAT_TOLERANCE) >= 0.95


def test_speed_for_four_minutes(tmp_path):
    warm = tmp_path / "warm.wav"
    sf.write(warm, make_track(128, [(DROP, 2)])[0], SR)
    analyze_music(warm)  # the first call pays for librosa's lazy imports
    audio, _ = make_track(130, [(DROP, 16), (BREAK, 8), (BUILD, 8), (DROP, 16)] * 3)
    path = tmp_path / "long.wav"
    sf.write(path, audio, SR)
    start = time.perf_counter()
    result = analyze_music(path)
    assert result.duration > 200
    assert time.perf_counter() - start < 15


def test_silence_and_tiny_files_do_not_crash(tmp_path):
    for seconds in (0.5, 6.0):
        path = tmp_path / f"quiet_{seconds}.wav"
        sf.write(path, np.zeros(int(seconds * SR), dtype=np.float32), SR)
        result = analyze_music(path)
        assert result.drops == []
        assert set(result.downbeats) <= set(result.beats)


def joined_songs(tmp_path):
    """140 BPM song, then a 100 BPM song, each 32 bars starting on its first beat."""
    part = [(INTRO, 8), (BUILD, 8), (DROP, 16)]
    first, _ = make_track(140, part, seed=1)
    first = first[: round(32 * 240 / 140 * SR)]
    second, _ = make_track(100, part, seed=2)
    path = tmp_path / "set.wav"
    sf.write(path, np.concatenate([first, second]), SR)
    join = 32 * 240 / 140
    return path, join, [16 * 240 / 140, join + 16 * 240 / 100]


@pytest.mark.parametrize("shift", ["exact", "early", "late", "none"])
def test_two_songs_with_different_tempo(tmp_path, shift):
    path, join, drop_times = joined_songs(tmp_path)
    start = {
        "exact": [0, join],
        "early": [0, join - 6],
        "late": [0, join + 6],
        "none": [],
    }[shift]
    result = analyze_music(path, start)
    beats = np.array(result.beats)
    assert np.all(np.diff(beats) > 0)
    assert (
        np.diff(beats).min() > 0.35 * 60 / 140 / 0.6 * 0.6
    )  # no doubled beats at the join
    truth = np.concatenate(
        [np.arange(0, join, 60 / 140), join + np.arange(0, 32 * 2.4, 0.6)]
    )
    truth = truth[(truth < beats[-1]) & (np.abs(truth - join) > 12)]
    errors = np.array([np.min(np.abs(beats - t)) for t in truth])
    assert np.mean(errors <= BEAT_TOLERANCE) >= 0.97
    assert [d.time for d in result.drops] == [
        pytest.approx(t, abs=BEAT_TOLERANCE) for t in drop_times
    ]
    assert all(d.time in result.downbeats for d in result.drops)
    assert set(result.downbeats) <= set(result.beats)
    assert result.tempo == pytest.approx(120, abs=25)  # overall median of the two


def test_wandering_tempo_is_followed(tmp_path):
    audio, truth = make_wandering(124, 48)
    path = tmp_path / "live.wav"
    sf.write(path, audio, SR)
    beats = np.array(analyze_music(path).beats)
    truth = truth[(truth > 2) & (truth < beats[-1] - 2)]
    errors = np.array([np.min(np.abs(beats - t)) for t in truth])
    assert np.mean(errors <= BEAT_TOLERANCE) >= 0.95
    assert errors.max() < 0.08
    assert np.abs(np.diff(beats) - np.diff(np.sort(beats)).mean()).max() < 0.2
