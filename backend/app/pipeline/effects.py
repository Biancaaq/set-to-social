"""Picture effects of the render, as functions on single frames (uint8 BGR arrays).

Most effects sit on a hard cut: the outgoing shot builds up to it and the incoming one settles
after it, so they need no extra footage. Inside one shot the same effect is a beat pulse.
See docs/TRANSITIONS_PLAN.md for where the shapes and lengths come from.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import lru_cache

import cv2
import numpy as np

from app.pipeline.models import Look, TransitionKind

# Frames (at 30 fps) an effect builds up before its beat and settles after it.
SHAPE: dict[TransitionKind, tuple[int, int]] = {
    "flash": (2, 6),
    "zoom": (6, 6),
    "whip": (5, 5),
    "smear": (2, 5),
    "burn": (2, 6),
    "invert": (2, 1),
    "dip": (3, 4),
}
# Effects that change the brightness of the whole picture, and the least frames between two of
# them: 2.5 a second. WCAG 2.3.1 allows 3, because faster flashing can trigger seizures.
FLASHING = {"flash", "burn", "invert", "dip"}
FLASH_GAP = 12
CALMER: dict[TransitionKind, TransitionKind] = {"burn": "smear"}

SHUTTER_HOLD, SHUTTER_OPEN = 5, 22  # frames: first picture shown, then blades opening
SHUTTER_SLANT = 0.32
FOCUS_FRAMES = 48
FOCUS_SIGMA = 22.0


@dataclass(frozen=True)
class Accent:
    """One effect that peaks on output frame `frame`, the first frame of the new shot or beat."""

    frame: int
    kind: TransitionKind
    before: int
    after: int
    on_cut: bool = True

    def strength(self, frame: int) -> float:
        """0-1, 1 on the beat. Cubic: the build-up accelerates, the rest eases out."""
        d = frame - self.frame
        if d < 0:
            x = 1 + d / (self.before + 1)
        else:
            x = 1 - d / (self.after + 1)
        return max(0.0, min(1.0, x)) ** 3


def space_flashes(accents: Iterable[Accent]) -> list[Accent]:
    """Drop or calm flashing effects that follow each other too fast. Cuts win over pulses."""
    kept: list[Accent] = []
    lit: list[int] = []
    for a in sorted(accents, key=lambda a: (not a.on_cut, a.frame)):
        if a.kind in FLASHING:
            if any(abs(a.frame - f) < FLASH_GAP for f in lit):
                if a.kind not in CALMER:
                    continue
                a = replace(a, kind=CALMER[a.kind])
            else:
                lit.append(a.frame)
        kept.append(a)
    return sorted(kept, key=lambda a: a.frame)


def _warp(img: np.ndarray, scale: float, dx: float = 0.0) -> np.ndarray:
    """Scaled around the center and moved by dx pixels; the outside mirrors the picture."""
    h, w = img.shape[:2]
    matrix = np.array(
        [[scale, 0, (1 - scale) * w / 2 + dx], [0, scale, (1 - scale) * h / 2]],
        np.float32,
    )
    return cv2.warpAffine(
        img, matrix, (w, h), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT_101
    )


def _smear(img: np.ndarray, width: float, height: float) -> np.ndarray:
    """Motion blur over `width` x `height` pixels. Two box passes: one leaves visible edges."""
    size = (max(1, round(width)), max(1, round(height)))
    if size == (1, 1):
        return img
    return cv2.blur(cv2.blur(img, size), size)


def _radial(img: np.ndarray, amount: float) -> np.ndarray:
    """Zoom blur: each pass averages the picture with a larger copy and halves the step."""
    for _ in range(5):
        if amount < 0.002:
            break
        img = cv2.addWeighted(img, 0.5, _warp(img, 1 + amount), 0.5, 0)
        amount /= 2
    return img


def _expose(img: np.ndarray, gain: float, white: float) -> np.ndarray:
    """Brighter by `gain`, then mixed with `white` (0-1), clipped like a blown-out sensor."""
    white = min(white, 0.9)
    return cv2.convertScaleAbs(img, alpha=gain * (1 - white), beta=255 * white)


def apply_accent(
    img: np.ndarray, accent: Accent, frame: int, intensity: float = 1.0
) -> np.ndarray:
    """The picture on `frame` with the effect on it."""
    s = accent.strength(frame)
    if s <= 0 or intensity <= 0:
        return img
    if accent.kind == "invert":
        # A negative has no halves: on for its few frames. Colorless, as in the reference.
        return cv2.bitwise_not(grade(img, "mono"))
    s = min(s * intensity, 1.5)
    h, w = img.shape[:2]
    leaving = frame < accent.frame
    if accent.kind == "flash":
        return _expose(img, 1 + 1.2 * s, 0.7 * s)
    if accent.kind == "dip":
        return cv2.convertScaleAbs(img, alpha=max(0.0, 1 - s), beta=0)
    if accent.kind == "smear":
        return _expose(_smear(img, 1, 0.16 * s * h), 1 + 0.25 * s, 0)
    if accent.kind == "burn":
        # Made for dark footage. Daylight is nearly white already and gets less.
        dark = 1 - cv2.mean(cv2.resize(img, (32, 32)))[1] / 255
        return _expose(_smear(img, 1, 0.16 * s * h), 1 + 2.4 * s * dark, 0.3 * s * dark)
    if accent.kind == "whip":  # both shots travel left, so it reads as one camera move
        moved = _warp(img, 1.0, (-0.4 if leaving else 0.4) * s * w)
        return _smear(moved, 0.3 * s * w, 1)
    if (
        accent.kind == "zoom"
    ):  # push into the old shot, arrive from further away in the new
        scale = 1 + 0.6 * s if leaving else 1 - 0.28 * s
        return _radial(_warp(img, scale), 0.22 * s)
    return img


def crossfade(old: np.ndarray, new: np.ndarray, share: float) -> np.ndarray:
    """`share` (0-1) of the way from old to new, eased at both ends."""
    x = share * share * (3 - 2 * share)
    return cv2.addWeighted(old, 1 - x, new, x, 0)


def focus(img: np.ndarray, frame: int) -> np.ndarray:
    """Opening: the picture comes into focus."""
    if frame >= FOCUS_FRAMES:
        return img
    sigma = FOCUS_SIGMA * (1 - frame / FOCUS_FRAMES) ** 2
    if sigma < 0.6:
        return img
    h, w = img.shape[:2]
    # A wide blur looks the same from a small copy and costs a fraction.
    small = cv2.resize(img, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    soft = cv2.GaussianBlur(small, (0, 0), max(sigma / 4, 0.3))
    soft = cv2.resize(soft, (w, h), interpolation=cv2.INTER_LINEAR)
    mix = min(1.0, sigma / 4)  # fades back to the sharp original at the end
    return cv2.addWeighted(soft, mix, img, 1 - mix, 0)


def shutter(img: np.ndarray, frame: int) -> np.ndarray:
    """Opening: the first picture, then black, then two slanted blades open on it.

    The picture comes first so the video doesn't have a black thumbnail.
    """
    t = frame - SHUTTER_HOLD
    if t < 0 or t >= SHUTTER_OPEN:
        return img
    x = 1 - (1 - t / SHUTTER_OPEN) ** 3
    h, w = img.shape[:2]
    slant = SHUTTER_SLANT * w * (1 - 2 * x) / 2  # the blades turn while they open
    gap = x * (h / 2 + SHUTTER_SLANT * w)
    mask = np.zeros((h, w), np.uint8)
    top, bottom = h / 2 - gap, h / 2 + gap
    corners = np.array(
        [(0, top + slant), (w, top - slant), (w, bottom + slant), (0, bottom - slant)]
    )
    cv2.fillConvexPoly(mask, corners.round().astype(np.int32), 255, cv2.LINE_AA)
    return cv2.bitwise_and(img, cv2.merge([mask] * 3))


INTROS = {"focus": focus, "shutter": shutter}


def _curve(contrast: float, lift: float = 0.0) -> np.ndarray:
    """Tone table: an S-curve of the given strength, with black raised by `lift`."""
    x = np.linspace(0, 1, 256)
    y = x + contrast * (x * x * (3 - 2 * x) - x)
    return lift + (1 - lift) * y


@lru_cache
def _look(look: Look) -> tuple[np.ndarray, np.ndarray]:
    """Color matrix (BGR) and tone table per channel."""
    luma = np.array([0.0722, 0.7152, 0.2126])
    saturation, curves = {
        "none": (1.0, [_curve(0)] * 3),
        "vivid": (1.22, [_curve(0.35, 0.02), _curve(0.35), _curve(0.4)]),
        "mono": (0.0, [_curve(0.6)] * 3),
        "warm": (0.92, [_curve(0.3) * 0.9, _curve(0.3, 0.015), _curve(0.25, 0.03)]),
    }[look]
    matrix = saturation * np.eye(3) + (1 - saturation) * np.tile(luma, (3, 1))
    table = np.stack(curves, axis=1) * 255
    return matrix.astype(np.float32), table.round().astype(np.uint8)[None]


def grade(img: np.ndarray, look: Look) -> np.ndarray:
    if look == "none":
        return img
    matrix, table = _look(look)
    return cv2.LUT(cv2.transform(img, matrix), table)


@dataclass(frozen=True)
class Title:
    """Text drawn once, then laid over the frames."""

    top: int
    left: int
    alpha: np.ndarray  # float 0-1, (height, width, 1)
    shade: np.ndarray  # the soft shadow that keeps it readable on bright footage

    def draw(self, img: np.ndarray, opacity: float) -> None:
        """Onto the frame, in place."""
        if opacity <= 0:
            return
        h, w = self.alpha.shape[:2]
        area = img[self.top : self.top + h, self.left : self.left + w]
        dark = area * (1 - self.shade * opacity)
        a = self.alpha * opacity
        area[:] = (dark * (1 - a) + 255 * a).round().astype(np.uint8)


def _text_width(text: str, font: cv2.FontFace, size: int, weight: int) -> int:
    return cv2.getTextSize((0, 0), text, (0, 0), font, size, weight)[2]


def make_title(
    text: str, size: int, weight: int, center_y: float, width: int, height: int
) -> Title | None:
    """Centered text, wrapped and shrunk to fit 80% of the width and three lines."""
    words = text.split()
    if not words:
        return None
    font = cv2.FontFace("sans")
    limit = round(width * 0.8)
    while True:
        lines = [words[0]]
        for word in words[1:]:
            longer = f"{lines[-1]} {word}"
            if _text_width(longer, font, size, weight) <= limit:
                lines[-1] = longer
            else:
                lines.append(word)
        widest = max(_text_width(line, font, size, weight) for line in lines)
        if size <= 12 or (len(lines) <= 3 and widest <= limit):
            break
        size -= 4
    step, pad = round(size * 1.12), size
    canvas = np.zeros((step * len(lines) + 2 * pad, width, 3), np.uint8)
    for i, line in enumerate(lines):
        x = (width - _text_width(line, font, size, weight)) // 2
        baseline = pad + i * step + round(size * 0.86)
        cv2.putText(canvas, line, (x, baseline), (255,) * 3, font, size, weight)
    alpha = canvas[:, :, :1].astype(np.float32) / 255
    shade = cv2.GaussianBlur(alpha, (0, 0), size / 5)[:, :, None]
    top = round(center_y * height - canvas.shape[0] / 2)
    return Title(
        top=max(0, min(top, height - canvas.shape[0])),
        left=0,
        alpha=alpha,
        shade=np.minimum(shade * 0.9, 0.6),
    )
