"""Synthetic audio for sync tests: a music-like reference and a degraded phone copy."""

import wave

import numpy as np
from scipy import signal

SR = 16_000


def make_reference(seconds: float, seed: int = 0, bpm: float = 124.0) -> np.ndarray:
    """Beat-driven noise and tones whose texture changes every few seconds."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    beat = 60.0 / bpm
    for k in range(int(seconds / beat) + 1):  # kicks and hats with random timbre
        i = int(k * beat * SR)
        length = int(rng.uniform(0.05, 0.25) * SR)
        j = min(i + length, n)
        if j <= i:
            continue
        env = np.exp(-np.linspace(0, rng.uniform(4, 9), j - i))
        out[i:j] += env * rng.normal(size=j - i) * rng.uniform(0.3, 1.0)
    for seg in range(int(seconds / 3) + 1):  # a new "chord" every 3 s
        lo, hi = seg * 3 * SR, min((seg + 1) * 3 * SR, n)
        if lo >= n:
            break
        for f in rng.uniform(100, 2500, size=4):
            out[lo:hi] += 0.15 * np.sin(2 * np.pi * f * t[lo:hi])
    return (out / np.abs(out).max()).astype(np.float32)


def phone_copy(
    ref: np.ndarray,
    start_s: float,
    length_s: float,
    seed: int = 1,
    snr_db: float = 3.0,
    drift_ppm: float = 0.0,
) -> np.ndarray:
    """What a phone in the crowd records: band-limited, reverberant, noisy, clipped."""
    rng = np.random.default_rng(seed)
    a, b = int(start_s * SR), int((start_s + length_s) * SR)
    seg = ref[a : b + SR].astype(np.float64)
    if drift_ppm:  # the phone's clock runs fast or slow: same sound, stretched in time
        stretched = round(seg.size / (1 + drift_ppm * 1e-6))
        seg = signal.resample(seg, stretched)
    seg = seg[: int(length_s * SR)]
    sos = signal.butter(4, [250, 5000], btype="band", fs=SR, output="sos")
    seg = signal.sosfilt(sos, seg)
    rir = rng.normal(size=int(0.3 * SR)) * np.exp(-np.linspace(0, 8, int(0.3 * SR)))
    rir[0] = 1.0
    seg = signal.fftconvolve(seg, rir)[: seg.size]
    noise = rng.normal(size=seg.size)
    seg = seg + noise * np.sqrt(np.mean(seg**2) / 10 ** (snr_db / 10))
    seg = np.tanh(2.0 * seg / np.abs(seg).max())
    return seg.astype(np.float32)


def write_wav(path, samples: np.ndarray) -> None:
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
