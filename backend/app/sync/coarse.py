"""Coarse stage: match slow spectral-envelope changes, which survive drift and reverb.

Both signals are turned into log band energies at a 10 ms hop, then correlated over the
whole reference. This is accurate to a few frames (tens of ms); the fine PHAT stage in
matcher.py then pins the offset down to the sample.
"""

import itertools

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy import fft as sfft
from scipy.ndimage import uniform_filter1d
from scipy.signal import fftconvolve

N_FFT = 1024
HOP = 160  # 10 ms at 16 kHz
N_BANDS = 24
BAND_HZ = (200.0, 5000.0)  # phones and soundboards agree here
DETREND_FRAMES = 100  # 1 s: keep changes, drop the steady level and EQ
NEIGHBOUR_FRAMES = 20  # candidates this close (200 ms) are the same peak


def features(x: np.ndarray, sr: int) -> np.ndarray:
    """(N_BANDS, frames) detrended log band energies. Frame k covers x[k*HOP : k*HOP+N_FFT]."""
    edges = np.geomspace(BAND_HZ[0], BAND_HZ[1], N_BANDS + 1)
    freqs = sfft.rfftfreq(N_FFT, 1.0 / sr)
    bank = np.stack(
        [
            ((freqs >= lo) & (freqs < hi)).astype(np.float32)
            for lo, hi in itertools.pairwise(edges)
        ],
        axis=1,
    )
    if x.size < N_FFT:
        return np.zeros((N_BANDS, 0), dtype=np.float32)
    frames = sliding_window_view(x.astype(np.float32), N_FFT)[::HOP]
    window = np.hanning(N_FFT).astype(np.float32)
    out = np.empty((frames.shape[0], N_BANDS), dtype=np.float32)
    for a in range(
        0, frames.shape[0], 2000
    ):  # chunked, so an hour of audio stays small
        spec = sfft.rfft(frames[a : a + 2000] * window, axis=1)
        out[a : a + 2000] = np.abs(spec) ** 2 @ bank
    logs = np.log10(out + 1e-10).T
    logs = logs - uniform_filter1d(logs, DETREND_FRAMES, axis=1, mode="nearest")
    scale = logs.std(axis=1, keepdims=True)
    return (logs / np.maximum(scale, 1e-6)).astype(np.float32)


def _correlate(ref_f: np.ndarray, q_f: np.ndarray) -> np.ndarray:
    """Normalised correlation of the query features at every frame lag of the reference."""
    n = q_f.shape[1]
    lags = ref_f.shape[1] - n + 1
    total = None
    for b in range(N_BANDS):
        c = fftconvolve(ref_f[b], q_f[b, ::-1], mode="valid")
        total = c if total is None else total + c
    energy = np.concatenate(
        ([0.0], np.cumsum((ref_f.astype(np.float64) ** 2).sum(axis=0)))
    )
    window = energy[n : n + lags] - energy[:lags]
    query_energy = (q_f.astype(np.float64) ** 2).sum()
    if query_energy <= 0:
        return np.full(lags, -np.inf)
    return total / np.sqrt(np.maximum(window, 1e-9) * query_energy)


def candidates(
    ref_f: np.ndarray,
    q_f: np.ndarray,
    sr: int,
    k: int = 8,
    min_s: float = 0.0,
    max_s: float | None = None,
) -> list[float]:
    """Up to `k` likely start times (seconds) of the query in the reference, best first.

    The envelope has a comb of near-equal peaks (one per beat), so this only proposes
    places to check. The precise stage decides which one is real.
    """
    if q_f.shape[1] == 0 or ref_f.shape[1] < q_f.shape[1]:
        return []
    corr = _correlate(ref_f, q_f)
    frame_s = HOP / sr
    lo = max(int(min_s / frame_s), 0)
    hi = corr.size if max_s is None else min(int(max_s / frame_s) + 1, corr.size)
    window = np.nan_to_num(corr[lo:hi], nan=-np.inf)
    found: list[float] = []
    for _ in range(k):
        if window.size == 0:
            break
        i = int(np.argmax(window))
        if not np.isfinite(window[i]):
            break
        found.append((lo + i) * frame_s)
        window[max(i - NEIGHBOUR_FRAMES, 0) : i + NEIGHBOUR_FRAMES + 1] = -np.inf
    return found
