"""Scorer tests on synthetic concert footage: dark, with bright colored lights and a static rig."""

import subprocess
from itertools import pairwise
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.pipeline import scorers
from app.pipeline.models import WEIGHTS, Score, SyncedClip
from app.pipeline.scorers import analyze_clip, make_windows

SECONDS = 3
FPS = 30


def write_video(path: Path, frames: list[np.ndarray]) -> None:
    height, width = frames[0].shape[:2]
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgr24",
        "-s",
        f"{width}x{height}",
    ]
    cmd += [
        "-r",
        str(FPS),
        "-i",
        "-",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "16",
    ]
    cmd += ["-pix_fmt", "yuv420p", str(path)]
    done = subprocess.run(
        cmd,
        input=b"".join(f.tobytes() for f in frames),
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()


def concert(
    width: int = 180,
    height: int = 320,
    *,
    shake: int = 0,
    blur: float = 0,
    dark: float = 1.0,
    noise: float = 0,
    frozen: bool = False,
    flicker: bool = False,
    object_x: float | None = None,
    blue_only: bool = False,
) -> list[np.ndarray]:
    """A static rig of bright bars and, unless frozen, three colored lights moving about.

    `shake` moves the camera at random, `flicker` strobes the colors, `object_x` replaces the
    lights by one big white circle around that share of the width.
    """
    rng = np.random.default_rng(1)
    margin = 30
    canvas = np.zeros((height + 2 * margin, width + 2 * margin, 3), np.uint8)
    for _ in range(50):
        x, y = rng.integers(0, canvas.shape[1]), rng.integers(0, canvas.shape[0])
        color = tuple(int(c) for c in rng.integers(80, 255, 3))
        cv2.rectangle(
            canvas,
            (x, y),
            (x + int(rng.integers(3, 20)), y + int(rng.integers(2, 6))),
            color,
            -1,
        )
    frames = []
    for i in range(SECONDS * FPS):
        t = 0 if frozen else i
        dx, dy = (
            (int(rng.normal(0, shake)), int(rng.normal(0, shake))) if shake else (0, 0)
        )
        frame = canvas[
            margin + dy : margin + dy + height, margin + dx : margin + dx + width
        ].copy()
        if object_x is not None:
            center = (
                int(object_x * width + 8 * np.sin(t / 6)),
                int(height / 2 + 30 * np.sin(t / 9)),
            )
            cv2.circle(frame, center, 22, (255, 255, 255), -1, cv2.LINE_AA)
        else:
            for k, color in enumerate([(255, 60, 60), (60, 255, 60), (60, 60, 255)]):
                center = (
                    int(width / 2 + 60 * np.sin(t / 7 + 2 * k)),
                    int(height / 2 + 90 * np.cos(t / 9 + k)),
                )
                cv2.circle(frame, center, 14, color, -1, cv2.LINE_AA)
        out = frame.astype(np.float32) * dark
        if (
            flicker and (i // 3) % 2 == 0
        ):  # a flash of washed-out colored light every other 0.1 s
            out = out * 0.3 + np.where(np.arange(3) == (i // 6) % 3, 150, 60).astype(
                np.float32
            )
        if blue_only:  # saturated blue light has almost no luma
            out[..., 1:] = 0
        if noise:
            out += rng.normal(0, noise, out.shape)
        out = np.clip(out, 0, 255).astype(np.uint8)
        frames.append(cv2.GaussianBlur(out, (0, 0), blur) if blur else out)
    return frames


def analyze(tmp_path: Path, name: str, **kwargs) -> dict[str, float | None]:
    """Mean of each scorer's value over the clip (None if it never answered)."""
    path = tmp_path / f"{name}.mp4"
    write_video(path, concert(**kwargs))
    clip = SyncedClip(
        id=name, contributor=name, original=path, proxy=path, duration=SECONDS, offset=0
    )
    windows = analyze_clip(clip).windows
    return {
        n: float(np.mean(v))
        if (v := [w.scores[n].value for w in windows if n in w.scores])
        else None
        for n in WEIGHTS
    }


@pytest.fixture(scope="module")
def results(
    tmp_path_factory: pytest.TempPathFactory,
) -> dict[str, dict[str, float | None]]:
    tmp = tmp_path_factory.mktemp("clips")
    cases = {
        "clean": {},
        "blurred": {"blur": 4},
        "black": {"dark": 0, "noise": 2},
        "dark_noisy_unfocused": {"dark": 0.12, "noise": 6, "blur": 2},
        "shaky": {"shake": 8},
        "frozen": {"frozen": True},
        "strobe": {"flicker": True},
        "blue_club": {"blue_only": True, "dark": 0.8},
    }
    return {name: analyze(tmp, name, **kwargs) for name, kwargs in cases.items()}


def test_registry_has_a_scorer_for_every_weight() -> None:
    assert set(scorers.SCORERS) == set(WEIGHTS)


def test_blur_lowers_sharpness(results: dict) -> None:
    assert results["clean"]["sharpness"] > 0.6
    assert results["blurred"]["sharpness"] < 0.3


def test_black_and_dark_noise_are_not_sharp_or_well_exposed(results: dict) -> None:
    assert results["clean"]["exposure"] > 0.8
    assert results["black"]["exposure"] < 0.1
    assert results["dark_noisy_unfocused"]["exposure"] < 0.1
    assert results["black"]["sharpness"] < 0.1
    assert results["dark_noisy_unfocused"]["sharpness"] < 0.1


def test_saturated_blue_club_light_counts_as_lit(results: dict) -> None:
    assert (
        results["blue_club"]["exposure"] > 0.6
    )  # judged by the brightest channel, not by luma
    assert results["blue_club"]["sharpness"] > 0.4
    assert results["blue_club"]["exposure"] > results["black"]["exposure"] + 0.5


def test_shake_lowers_stability_and_a_steady_rig_scores_high(results: dict) -> None:
    assert results["clean"]["stability"] > 0.8
    assert results["shaky"]["stability"] < 0.5


def test_tracking_failures_give_none_not_zero(results: dict) -> None:
    assert results["black"]["stability"] is None
    assert results["black"]["movement"] is None
    assert results["strobe"]["stability"] is None


def test_movement_needs_something_moving(results: dict) -> None:
    assert results["clean"]["movement"] > 0.2
    assert results["frozen"]["movement"] < 0.05


def test_light_show_needs_changing_light(results: dict) -> None:
    assert results["strobe"]["light_show"] > 0.8
    assert results["clean"]["light_show"] < 0.5
    assert results["frozen"]["light_show"] < 0.05


def test_scores_spread_across_cases(results: dict) -> None:
    for name in set(WEIGHTS) - {
        "framing"
    }:  # these clips are all vertical, so framing is always 1
        values = [r[name] for r in results.values() if r[name] is not None]
        assert max(values) - min(values) > 0.4, name


def test_a_failing_scorer_is_left_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(fd: object, spans: list) -> list[Score | None]:
        raise RuntimeError("broken")

    def unsure(fd: object, spans: list) -> list[Score | None]:
        return [None] * len(spans)

    monkeypatch.setitem(scorers.SCORERS, "boom", boom)
    monkeypatch.setitem(scorers.SCORERS, "unsure", unsure)
    path = tmp_path / "c.mp4"
    write_video(path, concert())
    clip = SyncedClip(
        id="c", contributor="c", original=path, proxy=path, duration=SECONDS, offset=0
    )
    for window in analyze_clip(clip).windows:
        assert "boom" not in window.scores and "unsure" not in window.scores
        assert set(window.scores) == set(WEIGHTS)


@pytest.mark.parametrize("duration", [0.4, 1.0, 2.7, 3.2, 9.379])
def test_windows_cover_the_clip_exactly(duration: float) -> None:
    windows = make_windows(duration)
    assert windows[0][0] == 0 and windows[-1][1] == duration
    assert all(a[1] == b[0] for a, b in pairwise(windows))
    assert all(0.4 <= end - start < 2 for start, end in windows)


@pytest.mark.parametrize("x", [0.15, 0.85])
def test_crop_follows_a_bright_moving_object(tmp_path: Path, x: float) -> None:
    path = tmp_path / "wide.mp4"
    write_video(path, concert(320, 180, object_x=x))
    clip = SyncedClip(
        id="w", contributor="w", original=path, proxy=path, duration=SECONDS, offset=0
    )
    analysis = analyze_clip(clip)
    for window in analysis.windows:
        assert window.crop_x == pytest.approx(x, abs=0.08)
        assert window.scores["framing"].value > 0.8


def test_vertical_footage_needs_no_crop(tmp_path: Path) -> None:
    path = tmp_path / "tall.mp4"
    write_video(path, concert(180, 320, object_x=0.2))
    clip = SyncedClip(
        id="t", contributor="t", original=path, proxy=path, duration=SECONDS, offset=0
    )
    for window in analyze_clip(clip).windows:
        assert window.crop_x == 0.5
        assert window.scores["framing"].value == 1.0
