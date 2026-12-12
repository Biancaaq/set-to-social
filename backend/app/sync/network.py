"""Sync without a soundboard recording: match clips to each other (spec IV-2).

Short windows of every clip are searched in every other clip. Two clips are linked only
when several windows agree on the same offset, so one lucky match never links anything.
The links form a graph; each connected group of clips gets one shared timeline, rooted
at its best-sounding clip. A clip with no confident link stays unsynced (IV-3).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Literal

import numpy as np

from app.sync import coarse
from app.sync.audio import SAMPLE_RATE
from app.sync.engine import _score
from app.sync.matcher import locate


@dataclass(frozen=True)
class NetworkConfig:
    window_s: float = 4.0
    stride_s: float = 2.0
    candidates: int = 3  # coarse spots per window that the precise stage checks
    fine_search_s: float = 0.15
    good_margin: float = 8.0
    min_window_confidence: float = 0.5
    agree_s: float = 0.06  # windows within this of each other agree on one offset
    windows_for_full_confidence: int = 4
    min_windows: int = 3  # two agreeing windows can be a repeated bar of music
    min_link_confidence: float = 0.5
    drift_min_span_s: float = 10.0  # only fit a drift when the overlap is this long
    drift_max_ppm: float = 500.0
    conflict_s: float = 0.1  # a cycle that does not close within this is a conflict
    sample_rate: int = SAMPLE_RATE


@dataclass
class _Clip:
    id: str
    samples: np.ndarray
    features: np.ndarray


@dataclass(frozen=True)
class Link:
    """Clip `b` starts at `offset_s` on the clock of clip `a`: t_a = offset + rate * t_b."""

    a: str
    b: str
    offset_s: float
    rate: float
    confidence: float
    windows: int
    overlap_s: float


@dataclass(frozen=True)
class Placement:
    id: str
    status: Literal["synced", "unsynced"]
    group: int | None = None  # clips in the same group share one timeline
    offset_s: float | None = None  # clip start on its group's timeline
    rate: float = 1.0  # timeline seconds per clip second
    confidence: float = 0.0
    reason: str | None = None


@dataclass(frozen=True)
class NetworkResult:
    placements: dict[str, Placement]
    links: list[Link]
    references: dict[int, str]  # group -> id of the clip whose sound is the reference
    conflicts: list[str] = field(default_factory=list)


def sound_quality(samples: np.ndarray, sample_rate: int = SAMPLE_RATE) -> float:
    """A rough score for how good a clip sounds: clean, not clipped, with dynamics."""
    if samples.size == 0:
        return 0.0
    clipped = float(np.mean(np.abs(samples) > 0.98))
    hop = max(sample_rate // 20, 1)
    n = samples.size // hop
    if n < 4:
        return 0.0
    rms = np.sqrt(np.mean(samples[: n * hop].reshape(n, hop) ** 2, axis=1))
    loud, quiet = np.percentile(rms, [90, 10])
    dynamics = np.clip(20 * np.log10((loud + 1e-6) / (quiet + 1e-6)) / 40, 0, 1)
    length = np.log10(samples.size / sample_rate + 1) / 3
    return float(dynamics * (1 - np.clip(clipped * 10, 0, 1)) + 0.1 * length)


# --- finding where windows of one clip sit in another ---


def _windows(src: _Clip, dst: _Clip, cfg: NetworkConfig):
    """Yield (window start in src, position in dst, confidence) for confident windows."""
    sr = cfg.sample_rate
    w = int(cfg.window_s * sr)
    hop = coarse.HOP
    step = max(int(cfg.stride_s * sr) // hop * hop, hop)  # whole feature frames
    for a in range(0, src.samples.size - w + 1, step):
        q = src.samples[a : a + w]
        if np.sqrt(np.mean(q**2)) < 1e-3:
            continue  # near silence matches anything and means nothing
        f0 = a // hop
        f1 = (a + w - coarse.N_FFT) // hop + 1
        spots = coarse.candidates(
            dst.features, src.features[:, f0:f1], sr, cfg.candidates
        )
        tried = [
            m
            for spot in spots
            if (
                m := locate(
                    dst.samples,
                    q,
                    sr,
                    (spot - cfg.fine_search_s, spot + cfg.fine_search_s),
                )
            )
            is not None
        ]
        if not tried:
            continue
        tried.sort(key=lambda m: m.margin, reverse=True)
        best = tried[0]
        rival = max(
            (m.margin for m in tried[1:] if abs(m.offset_s - best.offset_s) > 1.0),
            default=0.0,
        )
        ambiguity = rival / best.margin if best.margin > 0 else 0.0
        conf = _score(best.margin, ambiguity, cfg.good_margin)
        if conf >= cfg.min_window_confidence:
            yield a / sr, best.offset_s, conf


def _agreeing(evidence: list[tuple[float, float, float]], tol: float):
    """The largest group of (t_b, offset, confidence) whose offsets lie within `tol`."""
    ordered = sorted(evidence, key=lambda e: e[1])
    best: list[tuple[float, float, float]] = []
    j = 0
    for i in range(len(ordered)):
        while ordered[i][1] - ordered[j][1] > tol:
            j += 1
        if i - j + 1 > len(best):
            best = ordered[j : i + 1]
    return best


def _link(
    a: _Clip,
    b: _Clip,
    b_in_a: list[tuple[float, float, float]],
    a_in_b: list[tuple[float, float, float]],
    cfg: NetworkConfig,
) -> Link | None:
    """Combine the windows of b found in a and of a found in b into one link, or None."""
    # Both directions are turned into (t_b, offset, confidence), with offset = the time
    # on a's clock at which b's clock reads zero.
    evidence = [(t, pos - t, c) for t, pos, c in b_in_a]
    evidence += [(pos, t - pos, c) for t, pos, c in a_in_b]
    group = _agreeing(evidence, cfg.agree_s)
    if len(group) < cfg.min_windows:
        return None
    t_b = np.array([g[0] for g in group])
    offsets = np.array([g[1] for g in group])
    confs = np.array([g[2] for g in group])
    span = float(t_b.max() - t_b.min()) + cfg.window_s

    offset, slope = float(np.median(offsets)), 0.0
    if len(group) >= 4 and span - cfg.window_s >= cfg.drift_min_span_s:
        fitted_slope, intercept = np.polyfit(t_b, offsets, 1)
        if abs(fitted_slope) * 1e6 <= cfg.drift_max_ppm:
            offset, slope = float(intercept), float(fitted_slope)
    confidence = float(confs.mean()) * min(
        1.0, len(group) / cfg.windows_for_full_confidence
    )
    if confidence < cfg.min_link_confidence:
        return None
    return Link(a.id, b.id, offset, 1.0 + slope, confidence, len(group), span)


# --- putting the links together ---


def sync_clips(
    audio: Sequence[tuple[str, np.ndarray]],
    cfg: NetworkConfig = NetworkConfig(),
    progress: Callable[[int, int], None] | None = None,
) -> NetworkResult:
    """Place clips (id, mono samples at cfg.sample_rate) on shared timelines."""
    clips = [_Clip(cid, x, coarse.features(x, cfg.sample_rate)) for cid, x in audio]
    pairs = [(i, j) for i in range(len(clips)) for j in range(i + 1, len(clips))]
    links: list[Link] = []
    for n, (i, j) in enumerate(pairs):
        a, b = clips[i], clips[j]
        b_in_a = list(_windows(b, a, cfg))
        a_in_b = list(_windows(a, b, cfg))
        link = _link(a, b, b_in_a, a_in_b, cfg)
        if link:
            links.append(link)
        if progress:
            progress(n + 1, len(pairs))

    quality = {c.id: sound_quality(c.samples, cfg.sample_rate) for c in clips}
    return _solve([c.id for c in clips], links, quality, cfg)


def _solve(
    ids: list[str], links: list[Link], quality: dict[str, float], cfg: NetworkConfig
) -> NetworkResult:
    # Strongest links first; one that would close a cycle is a consistency check.
    parent = {i: i for i in ids}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    tree: dict[str, list[Link]] = {i: [] for i in ids}
    rejected: list[Link] = []
    for link in sorted(links, key=lambda k: k.confidence, reverse=True):
        ra, rb = find(link.a), find(link.b)
        if ra == rb:
            rejected.append(link)
            continue
        parent[ra] = rb
        tree[link.a].append(link)
        tree[link.b].append(link)

    groups: dict[str, list[str]] = {}
    for i in ids:
        groups.setdefault(find(i), []).append(i)

    placements: dict[str, Placement] = {}
    references: dict[int, str] = {}
    positions: dict[str, tuple[float, float, float]] = {}  # id -> offset, rate, conf
    group_no = 0
    for members in groups.values():
        if len(members) == 1:
            placements[members[0]] = Placement(
                members[0], "unsynced", reason="no other clip overlaps it"
            )
            continue
        root = max(members, key=lambda m: quality[m])
        references[group_no] = root
        positions[root] = (0.0, 1.0, 1.0)
        queue = [root]
        while queue:
            cur = queue.pop()
            off, rate, conf = positions[cur]
            for link in tree[cur]:
                other = link.b if link.a == cur else link.a
                if other in positions:
                    continue
                if link.a == cur:  # other = b: t_cur = o + r * t_b
                    o, r = link.offset_s, link.rate
                else:  # other = a: t_b = (t_a - o) / r
                    o, r = -link.offset_s / link.rate, 1.0 / link.rate
                positions[other] = (
                    off + rate * o,
                    rate * r,
                    min(conf, link.confidence),
                )
                queue.append(other)
        start = min(positions[m][0] for m in members)
        for m in members:
            off, rate, conf = positions[m]
            placements[m] = Placement(
                m, "synced", group_no, off - start, rate, conf if m != root else 1.0
            )
        group_no += 1

    conflicts = []
    for link in rejected:  # extra links must agree with where the tree put the clips
        pa, pb = placements[link.a], placements[link.b]
        if pa.status != "synced" or pa.group != pb.group:
            continue
        expected = (pb.offset_s - pa.offset_s) / pa.rate
        if abs(expected - link.offset_s) > cfg.conflict_s:
            conflicts.append(
                f"{link.a} and {link.b} overlap at {link.offset_s:.2f} s, "
                f"but the other links place them {expected:.2f} s apart"
            )
    return NetworkResult(placements, links, references, conflicts)


__all__ = ["Link", "NetworkConfig", "NetworkResult", "Placement", "sync_clips"]
