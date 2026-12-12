"""Step 1: beats, bars, energy and drops of the reference audio.

The file is read once in chunks into compact per-frame features (a 90-minute set needs
tens of MB, not GB). Tempo changes (and the approximate setlist starts) cut it into
sections; each section is analyzed alone and the results are joined.

Beats of a section: librosa's tracker gives a rough pulse. If the section keeps one tempo,
a grid fitted to the onsets replaces it (exact, no jitter, runs through drumless breaks);
otherwise the tracked beats are repaired and fitted by short local lines (follows a drummer,
no jitter). Drops are found per beat; they vote on which beat is the "1" of the bar, and
only then are snapped to downbeats.
"""

import itertools
from collections.abc import Sequence
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

from app.pipeline.models import Drop, MusicAnalysis

SR = 22050
HOP = 256
N_FFT = 2048
# a shorter window times onsets within a few ms
ONSET_FFT = 1024
N_MELS = 64
BASS_HZ = (20.0, 150.0)
TREBLE_HZ = (2000.0, 8000.0)

# frames per chunk read from the file (about 58 s)
CHUNK_FRAMES = 5000
# mel energy below this (dB) is treated as silence, so chunks agree with each other
MEL_FLOOR_DB = -30.0

# Sections
# window and step (half a window) of the sweep that looks for tempo changes
WINDOW_S = 20.0
# a window needs this much pulse (mean onset on the grid / overall mean) to give a tempo
WINDOW_CONTRAST = 1.5
# tempi closer than this (after folding octaves) are the same
SAME_TEMPO = 0.012
# the tempo search around the estimate of a window
WINDOW_SPREAD = 0.03
WINDOW_STEP = 0.0005
# clean music on each side of a change that gives the two grids
REF_S = 16.0
MIN_SECTION_S = 20.0
# a bin where the two grids differ by less than this (in mean onset units) is a draw
UNSURE_BIN = 0.3
# bins within this share of the best score are as good (ties go to the setlist, else the earliest)
PLATEAU = 0.1
# the new tempo must fit a window this much better than the current one to count as a change
BETTER_FIT = 1.15
# shortest stretch that can give a grid
MIN_GRID_S = 6.0
# fewest beats of a section that get bars and drops
MIN_SECTION_BEATS = 8
# a detected change this close to a setlist start is that song start, located exactly
SNAP_S = 25.0

# Beats: tracker, repair, grid fit
START_BPM = 120.0
# high: the tracker keeps its grid through quiet parts
TIGHTNESS = 200.0
# an interval this many periods long means beats are missing
GAP_RATIO = 1.5
# an interval this many periods short means a beat is doubled
DOUBLE_RATIO = 0.6
# beats each side used for the local period
PERIOD_WINDOW = 6
# tempo search of the grid fit around the tracker's, as a share
GRID_SPREAD = 0.015
GRID_STEP = 0.0002
GRID_PHASES = 64
# a beat this close to either end of the file still counts
EDGE_S = 0.02
# the first low hit this share of the strongest near a drop is the bass returning
FIRST_HIT = 0.3
# the bass returning at a drop this far from the nearest beat (share of a beat) moves the grid
HIT_OFFSET = 0.25
# without a drop, bass hits between beats this much stronger than on them flip the grid by half a beat
OFFBEAT_RATIO = 1.3

# Is the section on one grid? The grid must line up with the pulse almost as well as the
# tracked beats do (which follow anything); a drifting drummer makes the grid fall far behind.
STEADY_RATIO = 0.9
SUPPORT_TOL_S = 0.025

# Moving beats onto real onsets
# search radius around a beat
REFINE_S = 0.05
# the onset envelope peaks this much after a sharp attack (negative: before it)
ONSET_LAG_S = -0.010
# a peak this share of a typical one counts as a clear onset
REFINE_CLEAR = 0.35
MIN_CLEAR_BEATS = 8
# beats each side for the smoothed onset offset
REFINE_SMOOTH = 8
# most a single clear onset may move a tracked beat from the smooth offset
REFINE_JITTER_S = 0.012
# tracked beats are fitted by a line over this many beats each side, unclear ones count less
LINE_HALF = 8
UNCLEAR_WEIGHT = 0.3

# Energy: each curve is scaled between these percentiles of the file's own beats
ENERGY_LOW_PCT = 10
ENERGY_HIGH_PCT = 95
# a steady track must not stretch noise to 0-1
ENERGY_MIN_RANGE_DB = 6.0

# Drops
# bass level change, the two bars before vs the four after
MIN_DROP_JUMP_DB = 8.0
FULL_DROP_JUMP_DB = 30.0
# 8 bars
MIN_DROP_GAP_BEATS = 32
# bars before a drop this far under the loud part are silence (a song start)
SILENCE_MARGIN_DB = 30.0
# treble rise over the 4 bars before that counts as a full build-up
BUILDUP_FULL_DB = 6.0
LOUD_JUMP_FULL_DB = 10.0
# bass jump, loudness jump, build-up
DROP_WEIGHTS = (0.6, 0.25, 0.15)
# a beat this close to the bar's bass level counts as the bass being back
HIT_DB = 3.0
# drops outweigh the weak bar-position features
DROP_VOTE_WEIGHT = 3.0
EPS = 1e-10


def analyze_music(path: Path, song_starts: Sequence[float] = ()) -> MusicAnalysis:
    """Beats, bars, per-beat energy and drops of one audio file.

    song_starts are approximate (a few seconds off is fine); tempo changes in the audio
    are found anyway.
    """
    f = _frames(path)
    n = len(f["onset"])
    duration = n * HOP / SR
    bounds = _section_bounds(f, song_starts)
    spans = [(a * HOP / SR, b * HOP / SR) for a, b in itertools.pairwise(bounds)]
    raw = [
        _beat_times(_cut(f, a, b), (b - a) * HOP / SR) + a * HOP / SR
        for a, b in itertools.pairwise(bounds)
    ]
    sections = _join(spans, raw)
    beats = np.concatenate(sections)
    energy = np.full(len(beats), 0.5)
    loud = np.zeros(len(beats))
    bass = np.zeros(len(beats))
    downbeats: list[float] = []
    drops: list[Drop] = []
    done = []  # (slice into beats, valid)
    at = 0
    for (a, b), (start, _), sec in zip(
        itertools.pairwise(bounds), spans, sections, strict=True
    ):
        sl = slice(at, at + len(sec))
        at += len(sec)
        if len(sec) < MIN_SECTION_BEATS:
            continue
        bands = _beat_bands(_cut(f, a, b), sec - start, (b - a) * HOP / SR)
        loud[sl], bass[sl] = bands["loud"], bands["bass"]
        done.append(sl)
        cands = _drop_candidates(bands)
        phase = _bar_phase(_cut(f, a, b)["chroma"], sec - start, bands["bass"], cands)
        downbeats += [float(t) for t in sec[phase::4]]
        drops += _snap_drops(cands, phase, sec)
    if done:
        valid = np.concatenate([np.arange(sl.start, sl.stop) for sl in done])
        energy[valid] = _energy(loud[valid], bass[valid])
    tempo = 60.0 / float(np.median(np.diff(beats))) if len(beats) > 1 else 0.0
    return MusicAnalysis(
        duration=duration,
        tempo=tempo,
        beats=[float(t) for t in beats],
        downbeats=downbeats,
        energy=[float(e) for e in energy],
        drops=drops,
    )


def _cut(f: dict[str, np.ndarray], a: int, b: int) -> dict[str, np.ndarray]:
    return {k: v[..., a:b] for k, v in f.items()}


def _frames(path: Path) -> dict[str, np.ndarray]:
    """Per-frame features of the whole file, read chunk by chunk.

    onset (mel flux), low (kick/bass band rise), loud/bass/treble (band power), chroma.
    """
    info = sf.info(path)
    chunk_s = CHUNK_FRAMES * HOP / SR
    n_chunks = max(int(np.ceil(info.duration / chunk_s)), 1)
    f1 = librosa.fft_frequencies(sr=SR, n_fft=ONSET_FFT)
    f2 = librosa.fft_frequencies(sr=SR, n_fft=N_FFT)
    low_rows = (f1 >= BASS_HZ[0]) & (f1 <= BASS_HZ[1])
    bass_rows = (f2 >= BASS_HZ[0]) & (f2 <= BASS_HZ[1])
    treble_rows = (f2 >= TREBLE_HZ[0]) & (f2 <= TREBLE_HZ[1])
    parts: dict[str, list[np.ndarray]] = {
        k: [] for k in ("onset", "low", "loud", "bass", "treble", "chroma")
    }
    prev_db = prev_level = None
    for c in range(n_chunks):
        y, _ = librosa.load(
            path, sr=SR, mono=True, offset=c * chunk_s, duration=chunk_s
        )
        last = c == n_chunks - 1
        if not last:
            y = np.pad(y, (0, max(CHUNK_FRAMES * HOP - len(y), 0)))[
                : CHUNK_FRAMES * HOP
            ]
        y = np.pad(y, (0, max(N_FFT - len(y), 0)))
        power = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP)) ** 2
        short = np.abs(librosa.stft(y, n_fft=ONSET_FFT, hop_length=HOP)) ** 2
        keep = power.shape[1] if last else CHUNK_FRAMES
        power, short = power[:, :keep], short[:, :keep]
        db = np.maximum(
            librosa.power_to_db(
                librosa.feature.melspectrogram(S=short, sr=SR, n_mels=N_MELS),
                top_db=None,
            ),
            MEL_FLOOR_DB,
        )
        level = short[low_rows].sum(axis=0)
        before_db = db[:, :1] if prev_db is None else prev_db
        before_level = level[:1] if prev_level is None else prev_level
        steps = np.diff(np.hstack([before_db, db]), axis=1)
        parts["onset"].append(np.maximum(steps, 0.0).mean(axis=0))
        parts["low"].append(np.maximum(np.diff(np.append(before_level, level)), 0.0))
        prev_db, prev_level = db[:, -1:], level[-1:]
        parts["loud"].append(power.sum(axis=0))
        parts["bass"].append(power[bass_rows].sum(axis=0))
        parts["treble"].append(power[treble_rows].sum(axis=0))
        parts["chroma"].append(librosa.feature.chroma_stft(S=power, sr=SR, tuning=0.0))
    return {k: np.concatenate(v, axis=-1).astype(np.float32) for k, v in parts.items()}


def _same_tempo(p: float, q: float, tol: float = SAME_TEMPO) -> bool:
    """Periods agree, counting half and double tempo as the same."""
    r = p / q
    while r >= 1.4:
        r /= 2
    while r < 0.7:
        r *= 2
    return abs(r - 1) < tol


def _local_grid(onset: np.ndarray) -> tuple[float, float] | None:
    """(first beat time, period) of a stretch of onset envelope, or None without a pulse."""
    if len(onset) * HOP / SR < MIN_GRID_S:
        return None
    bpm = float(
        librosa.feature.tempo(
            onset_envelope=onset, sr=SR, hop_length=HOP, start_bpm=START_BPM
        )[0]
    )
    env = onset / (np.percentile(onset, 95) + EPS)
    grid = _fit_grid(env, 60.0 / bpm, len(onset) * HOP / SR, WINDOW_SPREAD, WINDOW_STEP)
    if len(grid) < 4:
        return None
    pulse = np.interp(grid, np.arange(len(env)) * HOP / SR, env).mean()
    if pulse < WINDOW_CONTRAST * env.mean():
        return None
    return float(grid[0]), float(np.median(np.diff(grid)))


def _tempo_changes(f: dict[str, np.ndarray], hints: Sequence[int] = ()) -> list[int]:
    """Frames where the tempo jumps to another one that then holds, located from the audio."""
    n = len(f["onset"])
    w = round(WINDOW_S * SR / HOP)
    wins = []
    for a in range(0, n - w + 1, w // 2):
        grid = _local_grid(f["onset"][a : a + w])
        if grid:
            wins.append((a, grid[1]))
    changes = []
    cur = wins[0][1] if wins else 0.0
    old = wins[0][0] if wins else 0
    for i in range(1, len(wins) - 1):
        (a1, p), (_, nxt) = wins[i], wins[i + 1]
        if _same_tempo(p, cur):
            cur, old = p, a1
        elif _same_tempo(nxt, p, 2 * SAME_TEMPO) and all(
            _fits_better(f["onset"][a : a + w], p, cur) for a in (a1, wins[i + 1][0])
        ):
            changes.append(_locate_change(f, old + w // 4, a1 + 3 * w // 4, hints))
            cur, old = p, a1
    return changes


def _comb(onset: np.ndarray, period: float) -> float:
    """Mean onset on the best grid of this period (tempo searched within half a percent)."""
    env = onset / (np.percentile(onset, 95) + EPS)
    t = np.arange(len(env)) * HOP / SR
    k = np.arange(int(len(env) * HOP / SR / period))
    best = 0.0
    for scale in (0.996, 1.0, 1.004):
        phases = np.linspace(0, period * scale, 48, endpoint=False)
        best = max(
            best,
            np.interp(phases[:, None] + k * period * scale, t, env).mean(axis=1).max(),
        )
    return float(best)


def _fits_better(onset: np.ndarray, new: float, old: float) -> bool:
    return _comb(onset, new) >= BETTER_FIT * _comb(onset, old)


def _locate_change(
    f: dict[str, np.ndarray], lo: int, hi: int, hints: Sequence[int] = ()
) -> int:
    """Frame in [lo, hi] where the music switches from the grid before it to the one after."""
    n = len(f["onset"])
    ref = round(REF_S * SR / HOP)
    left = _local_grid(f["onset"][max(0, lo - ref) : lo])
    right = _local_grid(f["onset"][hi : hi + ref])
    if not left or not right:
        return (lo + hi) // 2
    t_lo, t_hi = lo * HOP / SR, min(hi, n) * HOP / SR
    env = f["onset"][lo:hi] / (np.percentile(f["onset"][lo:hi], 95) + EPS)
    frame_t = t_lo + np.arange(len(env)) * HOP / SR
    bins = int(np.ceil(t_hi - t_lo))
    offs = np.arange(-0.03, 0.031, 0.01)
    score = []
    for (t0, p), base in ((left, max(0, lo - ref)), (right, hi)):
        t0 += base * HOP / SR
        times = t0 + p * np.arange(np.ceil((t_lo - t0) / p), (t_hi - t0) / p)
        sup = np.interp(times[:, None] + offs, frame_t, env).max(axis=1)
        idx = np.clip((times - t_lo).astype(int), 0, bins - 1)
        total = np.bincount(idx, sup, bins)
        score.append(total / np.maximum(np.bincount(idx, minlength=bins), 1))
    diff = score[0] - score[1]
    cum = np.cumsum(np.where(np.abs(diff) > UNSURE_BIN, diff, 0.0))
    near = np.flatnonzero(cum >= cum.max() - PLATEAU * (cum.max() - cum.min()))
    frames = lo + np.round((near + 1) * SR / HOP).astype(int)
    inside = [h for h in hints if lo <= h <= hi]
    if inside:  # setlist times are rough but break ties
        return int(frames[np.argmin(np.abs(frames - inside[0]))])
    return int(frames[0])


def _section_bounds(
    f: dict[str, np.ndarray], song_starts: Sequence[float]
) -> list[int]:
    """Frame indices that cut the file into sections, 0 and the end included."""
    n = len(f["onset"])
    snap = round(SNAP_S * SR / HOP)
    found = _tempo_changes(f, [round(s * SR / HOP) for s in song_starts])
    cuts = []
    for s in sorted(song_starts):
        t = round(s * SR / HOP)
        near = [d for d in found if abs(d - t) <= snap]
        cuts.append(min(near, key=lambda d: abs(d - t)) if near else t)
    cuts += [d for d in found if all(abs(d - c) > snap for c in cuts)]
    least = round(MIN_SECTION_S * SR / HOP)
    bounds = [0]
    for c in sorted(cuts):
        if c - bounds[-1] >= least and n - c >= least:
            bounds.append(c)
    return [*bounds, n]


def _join(spans: list[tuple[float, float]], raw: list[np.ndarray]) -> list[np.ndarray]:
    """Cut each section's beats to its span; no doubled beat where two sections meet."""
    out: list[np.ndarray] = []
    last = -np.inf
    for (start, end), beats in zip(spans, raw, strict=True):
        beats = beats[(beats >= start) & (beats < end)]
        if len(beats) > 1:
            period = float(np.median(np.diff(beats)))
            while len(beats) and beats[0] - last < DOUBLE_RATIO * period:
                beats = beats[1:]
        out.append(beats)
        if len(beats):
            last = beats[-1]
    return out


def _beat_times(sec: dict[str, np.ndarray], duration: float) -> np.ndarray:
    """Beat times of one section: one exact grid if the music is steady, else tracked beats."""
    onset, low = sec["onset"], sec["low"]
    _, frames = librosa.beat.beat_track(
        onset_envelope=onset,
        sr=SR,
        hop_length=HOP,
        start_bpm=START_BPM,
        tightness=TIGHTNESS,
        trim=False,
    )
    rough = librosa.frames_to_time(frames, sr=SR, hop_length=HOP)
    if len(rough) < 4:
        return rough
    rough = _repair(rough, onset)
    period = float(np.median(np.diff(rough)))
    env = onset / (np.percentile(onset, 95) + EPS)
    grid = _fit_grid(env, period, duration)
    pulse = env + low / (np.percentile(low, 95) + EPS)
    grid = _on_hits(grid, sec, duration)
    tracked = _on_hits(_refine(rough, onset), sec, duration)
    shift = _steady_shift(grid, tracked, onset, pulse)
    return _extend(grid + shift if shift is not None else tracked, duration)


def _on_hits(
    beats: np.ndarray, sec: dict[str, np.ndarray], duration: float
) -> np.ndarray:
    """Slide the beats by the offset between where the bass returns and the nearest beat.

    Offbeat hats and stabs can pull the tracker half a beat off the kick. Where the
    section has a drop the bass hit tells; otherwise bass hitting between beats does.
    """
    if len(beats) < MIN_SECTION_BEATS:
        return beats
    cands = _drop_candidates(_beat_bands(sec, beats, duration))
    period = float(np.median(np.diff(beats)))
    if not cands:
        return _on_kick(beats, sec["low"])
    phases = []
    for i, _, _ in cands:
        lo = max(0, round((beats[i] - period) * SR / HOP))
        hi = round((beats[i] + period) * SR / HOP) + 1
        window = sec["low"][lo:hi]
        # the first strong hit is the bass coming back (later ones may be bass notes)
        t = (lo + int(np.argmax(window >= FIRST_HIT * window.max()))) * HOP / SR
        phases.append(np.exp(2j * np.pi * (t - beats[i]) / period))
    offset = float(np.angle(np.mean(phases)) / (2 * np.pi))
    if abs(offset) <= HIT_OFFSET:
        return beats
    moved = beats + offset * period
    return moved[(moved >= 0) & (moved < duration - EDGE_S)]


def _extend(beats: np.ndarray, duration: float) -> np.ndarray:
    """Continue the grid before the first and after the last beat, to the file's ends."""
    period = float(np.median(np.diff(beats)))
    head = np.arange(beats[0] - period, -EDGE_S, -period)[::-1]
    tail = np.arange(beats[-1] + period, duration - EDGE_S, period)
    return np.concatenate([np.maximum(head, 0.0), beats, tail])


def _fit_grid(
    env: np.ndarray,
    period: float,
    duration: float,
    spread: float = GRID_SPREAD,
    step: float = GRID_STEP,
) -> np.ndarray:
    """Beat grid t0 + k*P that best lines up with the onset envelope (sub-frame precision)."""
    frame_t = np.arange(len(env)) * HOP / SR

    def score(periods: np.ndarray, phases: np.ndarray) -> np.ndarray:
        out = np.zeros((len(periods), len(phases)))
        for a, p in enumerate(periods):
            k = np.arange(int(duration / p))
            out[a] = np.interp(phases[:, None] + k * p, frame_t, env).sum(axis=1)
        return out

    periods = period * (1 + np.arange(-spread, spread + 1e-9, step))
    phases = np.linspace(0, period, GRID_PHASES, endpoint=False)
    a, b = np.unravel_index(
        np.argmax(score(periods, phases)), (len(periods), len(phases))
    )
    best_p, best_t = float(periods[a]), float(phases[b])
    fine_p = best_p * (1 + np.linspace(-step, step, 9))
    fine_t = best_t + np.linspace(-period / GRID_PHASES, period / GRID_PHASES, 9)
    a, b = np.unravel_index(np.argmax(score(fine_p, fine_t)), (9, 9))
    p, t0 = float(fine_p[a]), float(fine_t[b])
    return t0 + p * np.arange(int((duration - t0) / p) + 1)


def _support(beats: np.ndarray, pulse: np.ndarray) -> float:
    """Mean pulse within a few ms of the beats, as a multiple of the overall mean."""
    t = np.arange(len(pulse)) * HOP / SR
    offs = np.linspace(-SUPPORT_TOL_S, SUPPORT_TOL_S, 6)
    return float(np.interp(beats[:, None] + offs, t, pulse).max(axis=1).mean()) / (
        float(pulse.mean()) + EPS
    )


def _steady_shift(
    grid: np.ndarray, tracked: np.ndarray, onset: np.ndarray, pulse: np.ndarray
) -> float | None:
    """Offset that lines the grid up with real onsets, or None if the music isn't on one grid."""
    peak_t, _, clear = _peaks(grid, onset)
    if clear.sum() < MIN_CLEAR_BEATS:
        return None
    shift = float(np.median(peak_t[clear] - grid[clear])) - ONSET_LAG_S
    if _support(grid + shift, pulse) < STEADY_RATIO * _support(tracked, pulse):
        return None
    return shift


def _on_kick(beats: np.ndarray, low: np.ndarray) -> np.ndarray:
    """Slide the grid by half a beat if the bass hits harder between beats than on them."""
    mids = (beats[:-1] + beats[1:]) / 2

    def level(times: np.ndarray) -> float:
        k = np.round(times * SR / HOP).astype(int)
        return float(
            np.mean([low[max(j - 2, 0) : j + 3].max() for j in k if j < len(low)])
        )

    return mids if level(mids) > OFFBEAT_RATIO * level(beats[:-1]) else beats


def _repair(beats: np.ndarray, onset: np.ndarray) -> np.ndarray:
    """Fill gaps from the local period; drop the weaker of two beats too close together."""
    out = [beats[0]]
    for i in range(1, len(beats)):
        lo, hi = max(0, i - PERIOD_WINDOW), min(len(beats), i + PERIOD_WINDOW + 1)
        period = float(np.median(np.diff(beats[lo:hi])))
        gap = beats[i] - out[-1]
        if gap > GAP_RATIO * period:
            n = round(gap / period)
            out.extend(out[-1] + gap * k / n for k in range(1, n))
        elif gap < DOUBLE_RATIO * period:
            if _strength(onset, beats[i]) > _strength(onset, out[-1]) and len(out) > 1:
                out[-1] = beats[i]
            continue
        out.append(float(beats[i]))
    return np.array(out)


def _strength(onset: np.ndarray, t: float) -> float:
    k = round(t * SR / HOP)
    return float(onset[min(max(k, 0), len(onset) - 1)])


def _peaks(
    beats: np.ndarray, onset: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Onset peak time near each beat, its height, and whether it is a clear onset."""
    n = len(beats)
    width = round(REFINE_S * SR / HOP)
    peak_t = np.full(n, np.nan)
    peak_v = np.zeros(n)
    for i, t in enumerate(beats):
        k = round(t * SR / HOP)
        lo, hi = max(1, k - width), min(len(onset) - 1, k + width + 1)
        if hi - lo < 3:
            continue
        j = lo + int(np.argmax(onset[lo:hi]))
        if j in (lo, hi - 1):
            continue  # maximum at the edge of the search: not a peak
        a, b, c = onset[j - 1], onset[j], onset[j + 1]
        denom = a - 2 * b + c
        shift = 0.5 * (a - c) / denom if denom < 0 else 0.0
        peak_t[i] = (j + shift) * HOP / SR
        peak_v[i] = b
    found = ~np.isnan(peak_t)
    typical = np.percentile(peak_v[found], 75) if found.any() else 0.0
    return peak_t, peak_v, found & (peak_v >= REFINE_CLEAR * typical)


def _refine(beats: np.ndarray, onset: np.ndarray) -> np.ndarray:
    """Move tracked beats to real onsets by a smoothed offset (removes the tracker's bias).

    A single clear onset may add only a little on top, so beats without one keep the grid.
    """
    n = len(beats)
    peak_t, _, clear = _peaks(beats, onset)
    if not clear.any():
        return beats
    delta = np.where(clear, peak_t - beats - ONSET_LAG_S, np.nan)
    fallback = float(np.nanmedian(delta))
    smooth = np.empty(n)
    for i in range(n):
        window = delta[max(0, i - REFINE_SMOOTH) : i + REFINE_SMOOTH + 1]
        smooth[i] = np.nanmedian(window) if not np.all(np.isnan(window)) else fallback
    own = np.where(
        clear, np.clip(delta - smooth, -REFINE_JITTER_S, REFINE_JITTER_S), 0.0
    )
    rough = beats + smooth + own
    weight = np.where(clear, 1.0, UNCLEAR_WEIGHT)
    idx = np.arange(n)
    out = np.empty(n)
    for i in range(n):
        lo, hi = max(0, i - LINE_HALF), min(n, i + LINE_HALF + 1)
        x, y, w = idx[lo:hi] - i, rough[lo:hi], weight[lo:hi]
        xm, ym = np.average(x, weights=w), np.average(y, weights=w)
        var = np.average((x - xm) ** 2, weights=w)
        slope = np.average((x - xm) * (y - ym), weights=w) / var if var > 0 else 0.0
        out[i] = ym - slope * xm
    return out


def _beat_bands(
    f: dict[str, np.ndarray], beats: np.ndarray, duration: float
) -> dict[str, np.ndarray]:
    """Mean power per beat in total, bass and treble bands (linear power)."""
    period = float(np.median(np.diff(beats)))
    ends = np.append(beats[1:], min(beats[-1] + period, duration))
    n_frames = len(f["loud"])
    start = np.clip(np.round(beats * SR / HOP).astype(int), 0, n_frames - 1)
    stop = np.clip(np.round(ends * SR / HOP).astype(int), start + 1, n_frames)
    return {
        name: np.array(
            [f[name][a:b].mean() for a, b in zip(start, stop, strict=True)],
            dtype=float,
        )
        for name in ("loud", "bass", "treble")
    }


def _db(x: np.ndarray | float) -> np.ndarray | float:
    return 10.0 * np.log10(np.asarray(x) + EPS)


def _energy(loud: np.ndarray, bass: np.ndarray) -> np.ndarray:
    """Loudness and bass level per beat, each scaled between the file's own 10th and 95th percentile."""
    parts = []
    for p in (loud, bass):
        db = _db(p)
        lo, hi = np.percentile(db, [ENERGY_LOW_PCT, ENERGY_HIGH_PCT])
        parts.append(np.clip((db - lo) / max(hi - lo, ENERGY_MIN_RANGE_DB), 0.0, 1.0))
    return (parts[0] + parts[1]) / 2


def _bar_means(x: np.ndarray) -> np.ndarray:
    """Mean over the 4 beats starting at each beat (the last 3 hold shorter tails, never used)."""
    padded = np.concatenate([x, np.zeros(3)])
    return np.lib.stride_tricks.sliding_window_view(padded, 4).sum(axis=1) / 4


def _drop_candidates(bands: dict[str, np.ndarray]) -> list[tuple[int, float, str]]:
    """Beat indices where bass and kick return after a quiet stretch and stay. (index, strength, reason)"""
    n = len(bands["bass"])
    bass, loud, treble = (_bar_means(bands[k]) for k in ("bass", "loud", "treble"))
    loud_floor = np.percentile(_db(bands["loud"]), 95) - SILENCE_MARGIN_DB
    jumps = np.zeros(n)
    detail: dict[int, tuple[float, float]] = {}
    for i in range(8, n - 16):
        before = max(bass[i - 8], bass[i - 4])
        after = min(bass[i], bass[i + 4], (bass[i + 8] + bass[i + 12]) / 2)
        if _db(min(loud[i - 8], loud[i - 4])) < loud_floor:
            continue  # music starting out of silence
        jump = float(_db(after) - _db(before))
        if jump < MIN_DROP_JUMP_DB:
            continue
        loud_jump = float(
            _db(min(loud[i], loud[i + 4])) - _db(max(loud[i - 8], loud[i - 4]))
        )
        build = float(_db(treble[i - 4]) - _db(treble[i - 16])) if i >= 16 else 0.0
        parts = (
            min(jump / FULL_DROP_JUMP_DB, 1.0),
            float(np.clip(loud_jump / LOUD_JUMP_FULL_DB, 0, 1)),
            float(np.clip(build / BUILDUP_FULL_DB, 0, 1)),
        )
        detail[i] = (jump, parts[2])
        jumps[i] = sum(w * p for w, p in zip(DROP_WEIGHTS, parts, strict=True))
    out: list[tuple[int, float, str]] = []
    taken = np.zeros(n, dtype=bool)
    for i in sorted(detail, key=lambda k: (-detail[k][0], k)):
        if taken[max(0, i - MIN_DROP_GAP_BEATS + 1) : i + MIN_DROP_GAP_BEATS].any():
            continue
        taken[i] = True
        jump, build = detail[i]
        strength = float(np.clip(jumps[i], 0, 1))
        i = _hit_beat(i, bands["bass"], bass[i + 4])
        reason = f"bass and kick return (+{jump:.0f} dB)"
        out.append((i, strength, reason + (" after a build-up" if build > 0.3 else "")))
    return sorted(out)


def _hit_beat(i: int, bass: np.ndarray, level: float) -> int:
    """First beat near i where the bass is back at full level (risers leak a little ahead of it)."""
    floor = _db(level) - HIT_DB
    for j in range(max(i - 6, 1), min(i + 8, len(bass))):
        if _db(bass[j]) >= floor:
            return j
    return i


def _bar_phase(chroma: np.ndarray, beats: np.ndarray, bass: np.ndarray, cands) -> int:
    """Which of 4 beats is the "1": bass restarts, chord changes and drops vote."""
    n = len(beats)
    bass_up = np.maximum(np.diff(_db(bass), prepend=_db(bass[0])), 0.0)
    frame = np.clip(np.round(beats * SR / HOP).astype(int), 0, chroma.shape[1] - 1)
    per_beat = np.add.reduceat(chroma, frame, axis=1).T
    per_beat = per_beat / (np.linalg.norm(per_beat, axis=1, keepdims=True) + EPS)
    change = np.zeros(n)
    change[1:] = 1.0 - np.sum(per_beat[1:] * per_beat[:-1], axis=1)
    score = np.zeros(4)
    for feature in (bass_up, change):
        by_phase = np.array([feature[p::4].sum() for p in range(4)])
        score += by_phase / (by_phase.sum() + EPS) / 2
    votes = np.zeros(4)
    for i, strength, _ in cands:
        votes[i % 4] += strength
    if votes.sum() > 0:
        score += DROP_VOTE_WEIGHT * votes / votes.sum()
    return int(np.argmax(score))


def _snap_drops(cands, phase: int, beats: np.ndarray) -> list[Drop]:
    """Move each drop onto the nearest downbeat; keep only the stronger of two that collide."""
    best: dict[int, tuple[float, str]] = {}
    for i, strength, reason in cands:
        snapped = i + ((phase - i + 2) % 4 - 2)
        if snapped < 0 or snapped >= len(beats):
            continue
        if snapped not in best or strength > best[snapped][0]:
            best[snapped] = (strength, reason)
    kept: list[int] = []
    for i in sorted(best, key=lambda k: (-best[k][0], k)):
        if all(abs(i - j) >= MIN_DROP_GAP_BEATS for j in kept):
            kept.append(i)
    return [
        Drop(time=float(beats[i]), strength=best[i][0], reason=best[i][1])
        for i in sorted(kept)
    ]
