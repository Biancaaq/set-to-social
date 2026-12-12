"""Place one clip on the reference timeline, with a confidence and a drift check."""

from dataclasses import dataclass
from typing import Literal

import numpy as np

from app.sync import coarse
from app.sync.audio import SAMPLE_RATE
from app.sync.matcher import locate

MAX_NUDGE_MS = 200  # spec IV-5


@dataclass(frozen=True)
class SyncConfig:
    coarse_window_s: float = 15.0  # how much of the clip start drives the global search
    fine_window_s: float = 4.0  # short windows for the precise check at start and end
    min_clip_s: float = 4.0  # shorter than this we cannot check start and end apart
    min_confidence: float = 0.5  # below this the clip is unsynced (spec IV-3)
    candidates: int = 8  # spots from the coarse stage that the precise stage checks
    good_margin: float = 8.0  # peak margin that counts as full confidence
    fine_search_s: float = 0.15  # how far the precise stage may move the coarse answer
    max_drift_ms: float = 40.0  # total drift over the clip that we still accept (IV-4)
    sample_rate: int = SAMPLE_RATE


class Reference:
    """The reference audio plus the features derived from it, computed once."""

    def __init__(self, samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> None:
        self.samples = samples
        self.sample_rate = sample_rate
        self._features: np.ndarray | None = None

    @property
    def features(self) -> np.ndarray:
        if self._features is None:
            self._features = coarse.features(self.samples, self.sample_rate)
        return self._features


@dataclass(frozen=True)
class SyncResult:
    status: Literal["synced", "unsynced"]
    confidence: float  # 0..1; the weakest of the checks
    offset_s: float | None = None  # clip start on the reference timeline, seconds
    drift_ppm: float | None = None  # clock drift between start and end checks
    reason: str | None = None  # why it is unsynced


def _score(margin: float, ambiguity: float, good: float) -> float:
    strength = np.clip(margin / good, 0.0, 1.0)
    # An equally strong rival elsewhere (a repeated chorus) makes the placement a guess.
    distinct = 1.0 - np.clip((ambiguity - 0.6) / 0.4, 0.0, 1.0)
    return float(strength * distinct)


def _unsynced(reason: str, confidence: float = 0.0) -> SyncResult:
    return SyncResult(status="unsynced", confidence=confidence, reason=reason)


def _fine(
    ref: np.ndarray, window: np.ndarray, expected_s: float, spread_s: float, sr: int
):
    return locate(ref, window, sr, (expected_s - spread_s, expected_s + spread_s))


def sync_clip(
    reference: Reference,
    clip: np.ndarray,
    cfg: SyncConfig = SyncConfig(),
    search_s: tuple[float, float] | None = None,
) -> SyncResult:
    """Find where `clip` starts on `reference`. Clip is mono samples at cfg.sample_rate.

    `search_s` limits the clip's start time, for example to the setlist slot.
    A clip is only returned as synced when its start and its end both match.
    """
    sr = cfg.sample_rate
    duration = clip.size / sr
    if duration < cfg.min_clip_s:
        return _unsynced("clip too short to check start and end")

    # Stage 1: where in the reference could the start of the clip be?
    head = clip[: int(min(cfg.coarse_window_s, duration) * sr)]
    spots = coarse.candidates(
        reference.features,
        coarse.features(head, sr),
        sr,
        cfg.candidates,
        *(search_s or (0.0, None)),
    )

    # Stage 2: check each spot on a short window, where drift cannot smear the peak.
    w = int(min(cfg.fine_window_s, duration / 2) * sr)
    tail_gap = (clip.size - w) / sr
    spread = cfg.fine_search_s
    tried = [
        m
        for spot in spots
        if (m := _fine(reference.samples, clip[:w], spot, spread, sr)) is not None
    ]
    if not tried:
        return _unsynced("no match found")
    tried.sort(key=lambda m: m.margin, reverse=True)
    start = tried[0]
    rival = max(
        (m.margin for m in tried[1:] if abs(m.offset_s - start.offset_s) > 1.0),
        default=0.0,
    )
    ambiguity = rival / start.margin if start.margin > 0 else 0.0
    start_conf = _score(start.margin, ambiguity, cfg.good_margin)
    if start_conf < cfg.min_confidence:
        return _unsynced("start does not match the reference", start_conf)

    tail_spread = spread + cfg.max_drift_ms / 1000
    end = _fine(
        reference.samples, clip[-w:], start.offset_s + tail_gap, tail_spread, sr
    )
    if end is None:
        return _unsynced("clip runs past the end of the reference", start_conf)
    end_conf = _score(end.margin, 0.0, cfg.good_margin)
    confidence = min(start_conf, end_conf)
    if end_conf < cfg.min_confidence:
        return _unsynced("end does not match the reference", confidence)

    start_offset = start.offset_s
    end_offset = end.offset_s - tail_gap
    drift_s = end_offset - start_offset
    if abs(drift_s) * 1000 > cfg.max_drift_ms:
        return _unsynced(f"drift of {drift_s * 1000:.0f} ms over the clip", confidence)

    return SyncResult(
        status="synced",
        confidence=confidence,
        # One constant offset that keeps the worst-case error at half the drift.
        offset_s=(start_offset + end_offset) / 2,
        drift_ppm=drift_s / tail_gap * 1e6,
    )


def effective_offset(result: SyncResult, nudge_ms: float = 0.0) -> float:
    """The offset to use for rendering: the match plus staff's manual nudge (IV-5)."""
    if result.offset_s is None:
        raise ValueError("clip is not synced")
    if abs(nudge_ms) > MAX_NUDGE_MS:
        raise ValueError(f"nudge must be within ±{MAX_NUDGE_MS} ms")
    return result.offset_s + nudge_ms / 1000
