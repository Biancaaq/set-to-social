"""Find where a short query sits inside a longer reference (GCC-PHAT)."""

from dataclasses import dataclass

import numpy as np
from scipy import fft as sfft

# Phones and soundboards colour the sound differently, so only the lower band is used.
# Higher bins stop agreeing once a phone clock drifts. PHAT whitening keeps the peak
# sharp despite reverb.
BAND_HZ = (150.0, 3000.0)
EXCLUDE_S = 0.05  # ignore this much around the peak when measuring the noise floor
DISTINCT_S = 1.0  # a second peak closer than this is the same match, not a rival


@dataclass(frozen=True)
class Match:
    offset_s: float  # query start, in seconds on the reference timeline
    margin: float  # how far the peak stands above the noise a random match would reach
    ambiguity: float  # strength of the best rival peak relative to the best, 0..1


def _phat_blocks(ref: np.ndarray, query: np.ndarray, sr: int, beta: float):
    """Yield (block_start, correlation) for each block of the reference."""
    m = query.size
    block = int(2 ** np.ceil(np.log2(max(4 * m, 1 << 15))))
    if ref.size <= block:
        # One block holds the whole reference (the usual case for the short precise
        # search), so transform just that, not a power of two several times larger.
        block = sfft.next_fast_len(max(ref.size, m), real=True)
    step = block - m
    freqs = sfft.rfftfreq(block, 1.0 / sr)
    band = (freqs >= BAND_HZ[0]) & (freqs <= BAND_HZ[1])
    fq = np.conj(sfft.rfft(query, block))
    for start in range(0, max(ref.size - m, 0) + 1, step):
        seg = ref[start : start + block]
        spec = sfft.rfft(seg, block) * fq
        mag = np.abs(spec)
        spec = spec / (mag + 1e-3 * mag.mean() + 1e-12) ** beta
        spec[~band] = 0
        corr = sfft.irfft(spec, block)
        valid = min(block - m, ref.size - m - start) + 1
        yield start, corr[:valid]


def locate(
    ref: np.ndarray,
    query: np.ndarray,
    sr: int,
    search_s: tuple[float, float] | None = None,
    beta: float = 1.0,
) -> Match | None:
    """Best position of `query` in `ref`; `search_s` limits the query's start time.

    Returns None when the reference is shorter than the query or the window is empty.
    """
    base = 0
    if search_s is not None:
        base = max(int(np.floor(search_s[0] * sr)), 0)
        stop = min(int(np.ceil(search_s[1] * sr)) + query.size, ref.size)
        ref = ref[base:stop]
    if ref.size < query.size or query.size == 0:
        return None

    exclude = int(EXCLUDE_S * sr)
    distinct = int(DISTINCT_S * sr)
    peaks: list[tuple[float, int, float]] = []  # (z-score, absolute lag, raw value)
    n_lags = 0
    for start, corr in _phat_blocks(ref, query, sr, beta):
        n_lags += corr.size
        masked = corr
        for _ in range(2):  # strongest peak and the best rival in this block
            i = int(np.argmax(masked))
            lo, hi = max(i - exclude, 0), min(i + exclude + 1, corr.size)
            side = np.concatenate((corr[:lo], corr[hi:]))
            if side.size < 16 or side.std() <= 0:
                break
            peaks.append(((corr[i] - side.mean()) / side.std(), start + i, corr[i]))
            if masked is corr:
                masked = corr.copy()
            masked[lo:hi] = -np.inf
    if not peaks or n_lags == 0:
        return None

    peaks.sort(reverse=True)
    best_z, best_lag, _ = peaks[0]
    rival = next((p for p in peaks[1:] if abs(p[1] - best_lag) > distinct), None)
    ambiguity = max(rival[0] / best_z, 0.0) if rival and best_z > 0 else 0.0
    noise_z = float(np.sqrt(2 * np.log(max(n_lags, 2))))
    return Match(
        offset_s=(base + best_lag) / sr,
        margin=float(best_z - noise_z),
        ambiguity=float(min(ambiguity, 1.0)),
    )
