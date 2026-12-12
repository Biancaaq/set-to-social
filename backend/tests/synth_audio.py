"""Synthetic house-like tracks with known beats, bars and drops."""

import numpy as np

SR = 22050
PROGRESSION = (55.0, 43.65, 65.41, 49.0)  # A1 F1 C2 G1 roots, one per bar

INTRO = {"kick", "hats", "pad", "chords"}
BUILD = {"hats", "pad", "riser"}
DROP = {"kick", "bass", "hats", "chords", "pad"}
BREAK = {"pad", "chords"}
GAP = {"hats", "chords", "pad"}


def _decay(n: int, tau: float) -> np.ndarray:
    return np.exp(-np.arange(n) / (tau * SR))


def _kick() -> np.ndarray:
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    phase = 2 * np.pi * (50 * t - 100 * np.exp(-t * 30) / 30)
    return np.sin(phase) * _decay(n, 0.09) * 0.9


def _bass(freq: float, length: float) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    env = np.minimum(1, np.arange(n) / (0.005 * SR)) * np.minimum(
        1, (n - np.arange(n)) / (0.01 * SR)
    )
    return (
        (np.sin(2 * np.pi * freq * t) + 0.3 * np.sin(4 * np.pi * freq * t)) * env * 0.5
    )


def _chord(root: float, length: float) -> np.ndarray:
    n = int(length * SR)
    t = np.arange(n) / SR
    out = sum(np.sin(2 * np.pi * root * r * t) for r in (4, 5, 6)) * 0.07
    return (
        out
        * np.minimum(1, np.arange(n) / (0.01 * SR))
        * np.minimum(1, (n - np.arange(n)) / (0.05 * SR))
    )


def _add(out: np.ndarray, sound: np.ndarray, at: float) -> None:
    i = round(at * SR)
    if i < 0 or i >= len(out):
        return
    end = min(len(out), i + len(sound))
    out[i:end] += sound[: end - i]


def make_track(
    bpm: float,
    sections: list[tuple[set[str], int]],
    offset: float = 0.0,
    lead: float = 0.0,
    seed: int = 0,
):
    """Return (audio, bars_start_times). Each section is (layers, number of bars).

    offset is where bar 0 starts; lead is extra silence-free noise before it.
    """
    rng = np.random.default_rng(seed)
    beat = 60.0 / bpm
    n_bars = sum(b for _, b in sections)
    total = offset + n_bars * 4 * beat + 1.0
    out = rng.normal(0, 0.002, int(total * SR))
    kick = _kick()
    bar = 0
    for layers, count in sections:
        for k in range(count):
            t0 = offset + bar * 4 * beat
            root = PROGRESSION[bar % 4]
            if "pad" in layers:
                _add(out, _chord(root * 2, 4 * beat) * 0.6, t0)
            if "chords" in layers:
                for b in range(4):
                    _add(
                        out,
                        _chord(root * 4, beat * 0.4) * 1.5,
                        t0 + b * beat + beat / 2,
                    )
            if "riser" in layers:
                pos = (k + np.arange(int(4 * beat * SR)) / (4 * beat * SR)) / count
                noise = np.diff(rng.normal(0, 1, len(pos) + 1))
                _add(out, noise * (0.03 + 0.25 * pos**2), t0)
            for b in range(4):
                tb = t0 + b * beat
                if "kick" in layers:
                    _add(out, kick, tb)
                if "bass" in layers:
                    for off in (0.5, 0.75):
                        _add(out, _bass(root, beat * 0.2), tb + off * beat)
                if "hats" in layers:
                    n = int(0.04 * SR)
                    hat = np.diff(rng.normal(0, 1, n + 1)) * _decay(n, 0.01) * 0.15
                    _add(out, hat, tb + beat / 2)
            bar += 1
    return np.clip(out, -1, 1).astype(np.float32), offset


def make_wandering(
    base_bpm: float,
    bars: int,
    swing: float = 0.02,
    cycle_s: float = 45.0,
    seed: int = 0,
):
    """A drummer whose tempo wanders smoothly by +-swing. Returns (audio, beat times)."""
    rng = np.random.default_rng(seed)
    times = [0.3]
    while len(times) < bars * 4:
        bpm = base_bpm * (1 + swing * np.sin(2 * np.pi * times[-1] / cycle_s))
        times.append(times[-1] + 60.0 / bpm)
    out = rng.normal(0, 0.002, int((times[-1] + 3.0) * SR))
    kick = _kick()
    for i, t in enumerate(times):
        _add(out, kick, t)
        if i + 1 < len(times):
            mid = (t + times[i + 1]) / 2
            n = int(0.04 * SR)
            _add(out, np.diff(rng.normal(0, 1, n + 1)) * _decay(n, 0.01) * 0.15, mid)
            _add(out, _bass(PROGRESSION[(i // 4) % 4], 0.1), mid + 0.1)
        if i % 4 == 0:
            _add(out, _chord(PROGRESSION[(i // 4) % 4] * 4, 1.5), t)
    return np.clip(out, -1, 1).astype(np.float32), np.array(times)
