"""Quality scores per second of a clip, and the 9:16 crop center.

Frames are read once from the compressed copy at FPS and shared by all scorers through
FrameData. A scorer takes (FrameData, spans) and returns one Score or None per span, where a
span is a (first, last + 1) range of frame indexes. None means "can't tell": the score is left
out of that window. To add a scorer, write one function and add it to SCORERS (and WEIGHTS).
"""

import logging
import os
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, uniform_filter1d

from app.pipeline.media import read_frames
from app.pipeline.models import ClipAnalysis, Score, SyncedClip, Window

log = logging.getLogger(__name__)

FPS = 10
WINDOW = 1.0  # seconds
MIN_LAST_WINDOW = 0.5  # a shorter remainder is merged into the window before it
TARGET_ASPECT = 9 / 16
WORKERS = min(8, os.cpu_count() or 1)

# Exposure, on a 0-255 luma scale. Dark is fine if something is lit.
BRIGHT_P99 = (35.0, 110.0)  # the brightest 1% should reach this, and ...
BRIGHT_P998 = (60.0, 200.0)  # ... the brightest 0.2% this
RANGE_LOW, RANGE_HIGH = 30.0, 200.0  # p99 - p1: a flat picture is a covered lens or fog
CONTRAST_STD = (
    10.0,
    60.0,
)  # std of the light level; a flat or hazy picture sits low, scales 0.6-1
BLOWN_LEVEL = 245
BLOWN_SHARE_LOW, BLOWN_SHARE_HIGH = 0.1, 0.7  # share of whited-out pixels

# Sharpness: on real edges, the gradient at fine scale over the gradient at coarse scale. A step
# edge of blur b gives sqrt(b^2 + 4) / sqrt(b^2 + 1): 2 when crisp, towards 1 when blurred. It
# doesn't depend on brightness or contrast, and noise creates no edges at the coarse scale.
# Only the ridge of each edge counts, because the flanks of any edge give a ratio below 1.
SHARP_FINE_SIGMA, SHARP_COARSE_SIGMA = 1.0, 2.0
SHARP_EDGE_LEVEL = 4.0  # coarse gradient (luma per pixel) that counts as an edge ...
SHARP_EDGE_SHARE = 0.2  # ... or this share of the strongest edge, if higher
SHARP_MIN_EDGE_PIXELS = 0.0005  # share of the picture; fewer means nothing to focus on
SHARP_LOW, SHARP_HIGH = 1.1, 2.0

# Camera motion tracking.
MAX_CORNERS = 150
MIN_TRACKS = 10
MIN_INLIER_SHARE = 0.3
STROBE_LUMA_JUMP = 35.0  # frame-to-frame jump of the mean luma that breaks tracking
MIN_TRACKABLE_LUMA = 1.5  # mean luma of a frame that is black
TRACK_BRIGHTNESS = 200.0  # dark frames are brightened to about this before tracking
MAX_TRACK_GAIN = 8.0
SHAKE_SIGMA = 2.5  # frames; camera motion slower than this is a pan, faster is shake
MIN_TRACKED_SHARE = 0.5  # of a window's frames
STEADY_SHAKE, SHAKY_SHAKE = 0.006, 0.05  # rms jitter as a share of frame width

# Movement after removing camera motion.
MOVE_DIFF = 16.0  # luma change that counts as moved
MOVE_LOW, MOVE_HIGH = 0.01, 0.20  # share of the picture that moved

# Light show: brightness and color change between frames, camera motion removed, on a log scale.
LUMA_CHANGE_REF = 0.05  # relative to the frame's own brightness
CHROMA_CHANGE_REF = 0.05
LIGHT_LOW, LIGHT_HIGH = 0.5, 25.0

# Framing: share of the interest that the best crop keeps, beyond what a flat spread would give.
FRAMING_FULL = 0.75  # keeping this share of the interest is as good as framing gets
INTEREST_WEIGHTS = (0.5, 0.25, 0.25)  # movement, local contrast, brightness
MOVE_COLUMN_REF = 0.15
CONTRAST_REF = 40.0
CROP_SMOOTH = 1.0  # windows

Spans = list[tuple[int, int]]
Scorer = Callable[["FrameData", Spans], list[Score | None]]


def ramp(x: float, low: float, high: float) -> float:
    """0 at `low` and below, 1 at `high` and above, linear between."""
    return float(np.clip((x - low) / (high - low), 0.0, 1.0))


def pick(value: float, reasons: tuple[str, str, str]) -> Score:
    """Score with the reason for its band: good (>= 0.66), middling, bad."""
    text = reasons[0] if value >= 0.66 else reasons[1] if value >= 0.33 else reasons[2]
    return Score(value=round(value, 3), reason=text)


def per_item[T, R](fn: Callable[[T], R], items: Iterable[T]) -> list[R]:
    """Map over frames on several threads; OpenCV and NumPy release the GIL."""
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(fn, items))


@dataclass
class Pair:
    """What tracking found between a frame and the one before it."""

    step: np.ndarray  # x, y (share of width), rotation (radians / 2)
    moved: float  # share of the picture that moved on its own
    columns: np.ndarray  # share of each column that moved
    lights: np.ndarray  # change of mean B, G, R with camera motion removed


@dataclass
class Motion:
    """Per frame, compared with the one before it (frame 0 copies frame 1)."""

    ok: np.ndarray  # bool: camera motion could be measured
    jitter: np.ndarray  # high-frequency camera motion, share of frame width
    moved: np.ndarray
    moved_columns: np.ndarray  # (frames, width)
    lights: np.ndarray  # (frames, 3)


@dataclass
class FrameData:
    """Frames of one clip, plus everything the scorers share and compute once."""

    bgr: np.ndarray  # (frames, height, width, 3) uint8

    @property
    def count(self) -> int:
        return len(self.bgr)

    @property
    def aspect(self) -> float:
        return self.bgr.shape[2] / self.bgr.shape[1]

    @cached_property
    def gray(self) -> np.ndarray:
        return np.stack([cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in self.bgr])

    @cached_property
    def light(self) -> np.ndarray:
        """Brightest color channel per pixel: saturated blue or red stage light has almost no luma."""
        return self.bgr.max(axis=3)

    @cached_property
    def levels(self) -> np.ndarray:
        """(frames, 5): light level of the darkest 1%, the brightest 1%, the brightest 0.2%, blown share, std."""
        hist = np.stack(
            [np.bincount(f.ravel(), minlength=256) for f in self.light]
        ).cumsum(axis=1)
        share = hist / hist[:, -1:]
        below = lambda q: (share < q).sum(axis=1)
        blown = 1 - share[:, BLOWN_LEVEL - 1]
        std = self.light.reshape(self.count, -1).std(axis=1)
        return np.stack([below(0.01), below(0.99), below(0.998), blown, std], axis=1)

    @cached_property
    def motion(self) -> Motion:
        return track_motion(self)

    @cached_property
    def interest(self) -> np.ndarray:
        """(frames, width): how interesting each column is: movement, local contrast, brightness."""
        wm, wc, wb = INTEREST_WEIGHTS

        def one(k: int) -> np.ndarray:
            gray = self.gray[k]
            contrast = (
                np.hypot(
                    cv2.Sobel(gray, cv2.CV_32F, 1, 0), cv2.Sobel(gray, cv2.CV_32F, 0, 1)
                ).mean(axis=0)
                / 4
            )
            move = np.minimum(self.motion.moved_columns[k] / MOVE_COLUMN_REF, 1)
            return (
                wm * move
                + wc * np.minimum(contrast / CONTRAST_REF, 1)
                + wb * gray.mean(axis=0) / 255
            )

        return np.stack(per_item(one, range(self.count)))


def track_pair(fd: FrameData, k: int) -> Pair | None:
    """Camera motion from frame k-1 to k by sparse optical flow and a robust similarity transform."""
    gray, (height, width) = fd.gray, fd.gray.shape[1:]
    gain = min(
        MAX_TRACK_GAIN,
        max(
            1.0,
            TRACK_BRIGHTNESS
            / max(1.0, float(np.percentile(gray[k - 1 : k + 1, ::2, ::2], 99))),
        ),
    )
    prev, cur = (cv2.convertScaleAbs(gray[i], alpha=gain) for i in (k - 1, k))
    points = cv2.goodFeaturesToTrack(prev, MAX_CORNERS, 0.02, 8, blockSize=7)
    if points is None or len(points) < MIN_TRACKS:
        return None
    moved_to, found, _ = cv2.calcOpticalFlowPyrLK(
        prev, cur, points, None, winSize=(21, 21), maxLevel=3
    )
    found = found.ravel() == 1
    if found.sum() < MIN_TRACKS:
        return None
    center = np.array([width / 2, height / 2], np.float32)
    matrix, inliers = cv2.estimateAffinePartial2D(
        points[found, 0] - center,
        moved_to[found, 0] - center,
        method=cv2.RANSAC,
        ransacReprojThreshold=2.0,
    )
    if matrix is None or inliers.mean() < MIN_INLIER_SHARE:
        return None
    # Undo the camera motion on the previous frame; what still differs moved by itself.
    shift = matrix.copy()
    shift[:, 2] += (np.eye(2) - matrix[:, :2]) @ center
    warped_bgr = cv2.warpAffine(
        fd.bgr[k - 1], shift, (width, height), borderMode=cv2.BORDER_REPLICATE
    )
    warped = cv2.cvtColor(warped_bgr, cv2.COLOR_BGR2GRAY)
    diff = np.abs(
        cv2.GaussianBlur(gray[k], (0, 0), 1.0).astype(np.float32)
        - cv2.GaussianBlur(warped, (0, 0), 1.0)
    )
    diff -= np.median(diff[::2, ::2])  # a flicker of the whole frame is not movement
    rows, cols = int(height * 0.06), int(width * 0.06)
    inner = (slice(rows, height - rows), slice(cols, width - cols))
    active = diff[inner] > MOVE_DIFF
    columns = np.zeros(width)
    columns[inner[1]] = active.mean(axis=0)
    step = (
        matrix[0, 2] / width,
        matrix[1, 2] / width,
        0.5 * np.arctan2(matrix[1, 0], matrix[0, 0]),
    )
    lights = (fd.bgr[k][inner].astype(np.float32) - warped_bgr[inner]).mean(axis=(0, 1))
    return Pair(np.array(step), float(active.mean()), columns, lights)


def track_motion(fd: FrameData) -> Motion:
    """Global camera motion over the whole clip. Strobes and black frames can't be tracked."""
    count, width = fd.count, fd.bgr.shape[2]
    luma = fd.gray.reshape(count, -1).mean(axis=1)
    untrackable = np.zeros(count, bool)  # strobe flash or black frame
    untrackable[1:] = (np.minimum(luma[1:], luma[:-1]) < MIN_TRACKABLE_LUMA) | (
        np.abs(np.diff(luma)) > STROBE_LUMA_JUMP
    )
    pairs = [
        None,
        *per_item(
            lambda k: None if untrackable[k] else track_pair(fd, k), range(1, count)
        ),
    ]
    means = fd.bgr.reshape(count, -1, 3).mean(axis=1)
    raw_change = np.diff(means, axis=0, prepend=means[:1])
    ok = np.array([p is not None for p in pairs])
    steps = np.stack([p.step if p else np.zeros(3) for p in pairs])
    # A flash is a real light change even if the camera can't be tracked; a pan is not.
    lights = np.stack(
        [
            p.lights if p else (raw_change[k] if untrackable[k] else np.zeros(3))
            for k, p in enumerate(pairs)
        ]
    )
    moved = np.array([p.moved if p else 0.0 for p in pairs])
    columns = np.stack([p.columns if p else np.zeros(width) for p in pairs])
    if count > 1:
        ok[0], moved[0], columns[0], lights[0] = ok[1], moved[1], columns[1], lights[1]
    path = np.cumsum(steps, axis=0)
    jitter = np.linalg.norm(
        path - gaussian_filter1d(path, SHAKE_SIGMA, axis=0, mode="nearest"), axis=1
    )
    return Motion(ok, jitter, moved, columns, lights)


def mean_over(values: np.ndarray, spans: Spans) -> list[float]:
    return [float(values[a:b].mean()) for a, b in spans]


def exposure(fd: FrameData, spans: Spans) -> list[Score | None]:
    """Dark with lit areas is fine; black, covered, flat or whited-out is near 0.

    "Lit" counts both the brightest 1% and the brightest 0.2%, so a small lit deck in a dark club
    scores lower than a well-lit scene but far above a black frame.
    """
    low, high, peak, blown, std = fd.levels.T
    lit = 0.5 * np.array([ramp(v, *BRIGHT_P99) for v in high]) + 0.5 * np.array(
        [ramp(v, *BRIGHT_P998) for v in peak]
    )
    parts = {
        "too dark": lit,
        "flat or covered lens": np.array(
            [ramp(v, RANGE_LOW, RANGE_HIGH) for v in peak - low]
        ),
        "flat picture": 0.6 + 0.4 * np.array([ramp(v, *CONTRAST_STD) for v in std]),
        "washed out": 1
        - np.array([ramp(v, BLOWN_SHARE_LOW, BLOWN_SHARE_HIGH) for v in blown]),
    }
    scores: list[Score | None] = []
    for a, b in spans:
        worst = min(parts, key=lambda name: parts[name][a:b].mean())
        value = float(np.prod([p[a:b] for p in parts.values()], axis=0).mean())
        scores.append(pick(value, ("good exposure", worst, worst)))
    return scores


def frame_sharpness(light: np.ndarray) -> float:
    image = light.astype(np.float32)

    def gradient(sigma: float) -> np.ndarray:
        smooth = cv2.GaussianBlur(image, (0, 0), sigma)
        return (
            np.hypot(
                cv2.Scharr(smooth, cv2.CV_32F, 1, 0),
                cv2.Scharr(smooth, cv2.CV_32F, 0, 1),
            )
            / 32
        )

    coarse = gradient(SHARP_COARSE_SIGMA)
    strong = coarse > max(
        SHARP_EDGE_LEVEL, SHARP_EDGE_SHARE * np.percentile(coarse, 99)
    )
    ridge = strong & (coarse >= cv2.dilate(coarse, np.ones((5, 5), np.uint8)))
    if ridge.mean() < SHARP_MIN_EDGE_PIXELS:
        return 0.0
    fine = cv2.dilate(gradient(SHARP_FINE_SIGMA), np.ones((3, 3), np.uint8))
    return ramp(float(np.median(fine[ridge] / coarse[ridge])), SHARP_LOW, SHARP_HIGH)


def sharpness(fd: FrameData, spans: Spans) -> list[Score | None]:
    """How crisp the real edges are; noise, brightness and contrast don't count."""
    values = np.array(per_item(frame_sharpness, fd.light))
    return [
        pick(v, ("sharp", "slightly soft", "blurry")) for v in mean_over(values, spans)
    ]


def stability(fd: FrameData, spans: Spans) -> list[Score | None]:
    """High-frequency camera motion; smooth pans cost little. None where tracking failed."""
    motion = fd.motion
    scores: list[Score | None] = []
    for a, b in spans:
        good = motion.ok[a:b]
        if good.mean() < MIN_TRACKED_SHARE:
            scores.append(None)
            continue
        rms = float(np.sqrt(np.mean(motion.jitter[a:b][good] ** 2)))
        scores.append(
            pick(
                1 - ramp(rms, STEADY_SHAKE, SHAKY_SHAKE),
                ("steady camera", "slightly shaky", "shaky"),
            )
        )
    return scores


def movement(fd: FrameData, spans: Spans) -> list[Score | None]:
    """How much of the picture moves on its own, after removing the camera's motion."""
    motion = fd.motion
    scores: list[Score | None] = []
    for a, b in spans:
        good = motion.ok[a:b]
        if good.mean() < MIN_TRACKED_SHARE:
            scores.append(None)
            continue
        value = ramp(float(motion.moved[a:b][good].mean()), MOVE_LOW, MOVE_HIGH)
        scores.append(
            pick(value, ("lots of movement", "some movement", "static scene"))
        )
    return scores


def light_show(fd: FrameData, spans: Spans) -> list[Score | None]:
    """Changes in brightness and color between frames, with camera motion removed."""
    delta = fd.motion.lights
    level = fd.gray.reshape(fd.count, -1).mean(axis=1) + 10
    luma = np.abs(delta @ np.array([0.114, 0.587, 0.299])) / level
    chroma = np.hypot(delta[:, 2] - delta[:, 1], delta[:, 1] - delta[:, 0]) / level
    reasons = ("changing lights", "some light changes", "constant light")
    span = np.log(LIGHT_HIGH / LIGHT_LOW)
    changes = mean_over(luma / LUMA_CHANGE_REF + chroma / CHROMA_CHANGE_REF, spans)
    return [
        pick(ramp(float(np.log(max(c, 1e-6) / LIGHT_LOW)), 0, span), reasons)
        for c in changes
    ]


def best_crop(fd: FrameData, spans: Spans) -> tuple[list[float], list[float]]:
    """Center of the best 9:16 crop per span (share of width) and the interest share it keeps."""
    width = fd.bgr.shape[2]
    crop = min(1.0, TARGET_ASPECT / fd.aspect)
    if crop >= 0.999:
        return [0.5] * len(spans), [1.0] * len(spans)
    size = max(1, round(crop * width))
    centers: list[float] = []
    kept: list[float] = []
    for a, b in spans:
        profile = fd.interest[a:b].mean(axis=0) + 1e-3
        sums = uniform_filter1d(profile, size, mode="constant", cval=0.0) * size
        start = int(np.argmax(sums[size // 2 : width - (size - 1) // 2])) + size // 2
        centers.append((start + 0.5) / width)
        kept.append(float(sums[start] / profile.sum()))
    return centers, kept


def framing(fd: FrameData, spans: Spans) -> list[Score | None]:
    """How much of the interest the best 9:16 crop keeps, compared with a flat spread."""
    crop = min(1.0, TARGET_ASPECT / fd.aspect)
    if crop >= 0.999:
        return [Score(value=1.0, reason="vertical")] * len(spans)
    reasons = (
        "subject fits the crop",
        "action partly cut off",
        "action too spread out",
    )
    return [
        pick(ramp(kept, crop, FRAMING_FULL), reasons)
        for kept in best_crop(fd, spans)[1]
    ]


SCORERS: dict[str, Scorer] = {
    "sharpness": sharpness,
    "exposure": exposure,
    "stability": stability,
    "framing": framing,
    "movement": movement,
    "light_show": light_show,
}


def make_windows(duration: float) -> list[tuple[float, float]]:
    """1 s windows from 0 to duration exactly; a remainder under 0.5 s joins the last window."""
    whole = int(duration // WINDOW)
    edges = [float(i) * WINDOW for i in range(whole)]
    if whole == 0 or duration - whole * WINDOW >= MIN_LAST_WINDOW:
        edges.append(whole * WINDOW)
    edges.append(duration)
    return list(pairwise(edges))


def spans_of(windows: list[tuple[float, float]], count: int) -> Spans:
    """Frame index ranges of windows; every window gets at least one frame."""
    spans: Spans = []
    for start, end in windows:
        first = min(count - 1, round(start * FPS))
        spans.append((first, max(first + 1, min(count, round(end * FPS)))))
    return spans


def analyze_frames(clip_id: str, duration: float, fd: FrameData) -> ClipAnalysis:
    """Run every scorer over the windows; a scorer that raises or returns None is left out."""
    windows = make_windows(duration)
    spans = spans_of(windows, fd.count)
    results: dict[str, list[Score | None]] = {}
    for name, fn in SCORERS.items():
        try:
            found = fn(fd, spans)
        except Exception:  # one broken scorer must not lose the others
            log.exception("scorer %s failed on clip %s, left out", name, clip_id)
            continue
        if found is not None and len(found) == len(windows):
            results[name] = found
    centers = best_crop(fd, spans)[0]
    if len(centers) > 1:
        centers = gaussian_filter1d(np.array(centers), CROP_SMOOTH, mode="nearest")
    out = [
        Window(
            start=start,
            end=end,
            scores={n: r[i] for n, r in results.items() if r[i] is not None},
            crop_x=float(np.clip(centers[i], 0, 1)),
        )
        for i, (start, end) in enumerate(windows)
    ]
    return ClipAnalysis(clip_id=clip_id, windows=out)


def analyze_clip(clip: SyncedClip) -> ClipAnalysis:
    """Read the compressed copy once and score every second of it."""
    return analyze_frames(
        clip.id, clip.duration, FrameData(read_frames(Path(clip.proxy), FPS))
    )
