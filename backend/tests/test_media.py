"""Tests of the ffmpeg helpers on small generated clips."""

import subprocess
from pathlib import Path

import numpy as np
import pytest

from app.pipeline.media import (
    MediaError,
    flags,
    make_proxy,
    probe,
    read_frames,
    run,
    video_info,
)


def ffmpeg(*args: str) -> None:
    run(list(args))


def stream(path: Path, kind: str) -> dict:
    return next(s for s in probe(path)["streams"] if s["codec_type"] == kind)


def test_run_reports_the_useful_stderr_lines(tmp_path: Path) -> None:
    with pytest.raises(MediaError, match="No such file"):
        run(["-i", str(tmp_path / "missing.mp4"), "-f", "null", "-"])


def test_paths_with_spaces_and_apostrophes_work(tmp_path: Path) -> None:
    folder = tmp_path / "Dana's clips (final)"
    folder.mkdir()
    source = folder / "it's a clip.mp4"
    ffmpeg(
        *flags("-f lavfi -i testsrc=s=320x180:r=25:d=1 -pix_fmt yuv420p"), str(source)
    )
    proxy = folder / "out put" / "it's proxy.mp4"
    make_proxy(source, proxy)
    assert video_info(proxy).height == 180  # smaller than 540: not scaled up


def test_proxy_is_540_constant_30_fps_with_audio(tmp_path: Path) -> None:
    source = tmp_path / "wide.mp4"
    ffmpeg(
        *flags(
            "-f lavfi -i testsrc=s=1920x1080:r=24:d=2 -f lavfi -i sine=d=2 -c:v libx264 -c:a aac"
        ),
        str(source),
    )
    proxy = tmp_path / "wide_proxy.mp4"
    make_proxy(source, proxy)
    video = stream(proxy, "video")
    assert (video["width"], video["height"]) == (960, 540)
    assert (
        video["codec_name"] == "h264"
        and video["r_frame_rate"] == video["avg_frame_rate"] == "30/1"
    )
    assert stream(proxy, "audio")["codec_name"] == "aac"
    assert video_info(proxy).duration == pytest.approx(2.0, abs=0.1)


def test_proxy_applies_rotation_and_keeps_the_short_side(tmp_path: Path) -> None:
    coded = (
        tmp_path / "coded.mp4"
    )  # sideways pixels plus a rotation tag, as phones write them
    ffmpeg(
        *flags("-f lavfi -i testsrc=s=1280x720:r=30:d=1 -pix_fmt yuv420p"), str(coded)
    )
    source = tmp_path / "phone.mp4"
    ffmpeg(
        *flags("-display_rotation:v:0 90"),
        "-i",
        str(coded),
        *flags("-c copy"),
        str(source),
    )
    assert (video_info(source).width, video_info(source).height) == (720, 1280)
    proxy = tmp_path / "phone_proxy.mp4"
    make_proxy(source, proxy)
    info = video_info(proxy)
    assert (info.width, info.height, info.rotation) == (540, 960, 0)


def test_proxy_corrects_non_square_pixels(tmp_path: Path) -> None:
    source = tmp_path / "anamorphic.mp4"
    ffmpeg(
        *flags(
            "-f lavfi -i testsrc=s=720x576:r=25:d=1 -vf setsar=64/45 -pix_fmt yuv420p"
        ),
        str(source),
    )
    proxy = tmp_path / "anamorphic_proxy.mp4"
    make_proxy(source, proxy)
    info = video_info(proxy)
    assert info.height == 540 and info.width == pytest.approx(
        540 * 720 * 64 / 45 / 576, abs=2
    )


def test_proxy_keeps_the_clock_of_the_original(tmp_path: Path) -> None:
    """The picture starts 0.5 s after the sound and flashes white at 1.5 s of its own clock."""
    source = tmp_path / "late.mkv"
    video = (
        "color=c=black:s=320x240:r=25:d=3,geq=lum='if(gte(T,1.5),255,0)':cb=128:cr=128"
    )
    ffmpeg(
        "-itsoffset",
        "0.5",
        "-f",
        "lavfi",
        "-i",
        video,
        *flags("-f lavfi -i anullsrc -t 3 -pix_fmt yuv420p"),
        str(source),
    )
    proxy = tmp_path / "late_proxy.mp4"
    make_proxy(source, proxy)
    brightness = read_frames(proxy).mean(axis=(1, 2, 3))
    first_bright = int(np.argmax(brightness > 128))
    assert first_bright / 10 == pytest.approx(2.0, abs=0.11)  # clip time: 0.5 + 1.5


def test_hdr_is_tone_mapped_to_tagged_bt709(tmp_path: Path) -> None:
    width, height = 320, 180
    luma = np.full(
        (height, width), 239, np.uint16
    )  # HLG signal 0.2 on the right, 0.75 on the left
    luma[:, : width // 2] = 721
    chroma = np.full((height // 2, width // 2), 512, np.uint16)
    frame = luma.astype("<u2").tobytes() + chroma.astype("<u2").tobytes() * 2
    raw = tmp_path / "hlg0.mp4"
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        *flags(f"-f rawvideo -pix_fmt yuv420p10le -s {width}x{height} -r 30 -i -"),
    ]
    cmd += [
        *flags("-c:v libx264 -preset ultrafast -pix_fmt yuv420p10le -color_range tv"),
        str(raw),
    ]
    subprocess.run(cmd, input=frame * 15, check=True, capture_output=True)
    source = tmp_path / "hlg.mp4"  # tag it HLG, BT.2020
    tags = "h264_metadata=colour_primaries=9:transfer_characteristics=18:matrix_coefficients=9"
    ffmpeg("-i", str(raw), *flags("-c copy -bsf:v"), tags, str(source))
    assert video_info(source).hdr
    proxy = tmp_path / "hlg_proxy.mp4"
    make_proxy(source, proxy)
    video = stream(proxy, "video")
    assert (
        video["color_space"],
        video["color_transfer"],
        video["color_primaries"],
    ) == ("bt709",) * 3
    assert video["pix_fmt"] == "yuv420p"
    gray = read_frames(proxy).mean(axis=3)[3]
    assert (
        gray[:, :4].mean() > 150 and gray[:, -4:].mean() < 60
    )  # a bright and a dark half, not washed out


def test_read_frames_gives_small_bgr_frames_at_the_requested_rate(
    tmp_path: Path,
) -> None:
    source = tmp_path / "tall.mp4"
    ffmpeg(
        *flags("-f lavfi -i testsrc=s=540x960:r=30:d=3 -pix_fmt yuv420p"), str(source)
    )
    frames = read_frames(source, fps=10, long_side=320)
    assert frames.shape == (30, 320, 180, 3) and frames.dtype == np.uint8


def test_a_file_without_video_is_a_clear_error(tmp_path: Path) -> None:
    audio = tmp_path / "sound.wav"
    ffmpeg(*flags("-f lavfi -i sine=d=1"), str(audio))
    with pytest.raises(MediaError, match="no video stream"):
        make_proxy(audio, tmp_path / "x.mp4")
    assert not (tmp_path / "x.mp4").exists()
