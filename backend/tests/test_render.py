"""Render tests: clips carry their own timeline time as a code drawn in every frame.

Each frame shows 12 black/white blocks in the center, the timeline time of that frame counted in
2.5 ms steps from ORIGIN, and a colored band that says which clip it came from. After rendering,
every frame outside a transition must show its own timeline time, within one frame.
"""

import subprocess
import tempfile
from dataclasses import dataclass
from itertools import pairwise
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
from app.pipeline.models import (
    EditPlan,
    Event,
    Moment,
    Segment,
    Style,
    SyncedClip,
    Transition,
)
from app.pipeline.render import (
    FPS,
    HEIGHT,
    WIDTH,
    layout,
    render,
    styled,
    transition_frames,
)
from app.pipeline.templates import TEMPLATES, accent_for

START = 10.0  # timeline time of the moment's start
BITS = 12
ORIGIN, UNIT = 8.0, 0.0025
BANDS = {
    "red": (40, 40, 220),
    "green": (40, 200, 40),
    "blue": (220, 60, 40),
    "yellow": (30, 220, 220),
}  # BGR
VFR_GAP, VFR_WOBBLE = (
    0.0375,
    0.004,
)  # frame gaps of a variable-rate clip wobble between 30 and 45 ms


@dataclass
class Source:
    """How a test clip is stored: shape, timing and container quirks."""

    name: str
    band: str
    landscape: bool = False
    rotation: int = 0  # coded sideways, with a rotation tag
    vfr: bool = False
    fps: int = 30
    start: float = 0.0  # container start: the sound starts here
    video_lag: float = 0.0  # the picture starts this long after the sound
    suffix: str = ".mp4"


def frame_image(timeline: float, source: Source) -> np.ndarray:
    """One frame as the viewer sees it: a code of the timeline time and the clip's color band."""
    width, height, block = (640, 360, 16) if source.landscape else (360, 640, 28)
    img = np.full((height, width, 3), 90, np.uint8)
    img[:60] = BANDS[source.band]
    left = (width - BITS * block) // 2
    for i, bit in enumerate(format(round((timeline - ORIGIN) / UNIT), f"0{BITS}b")):
        img[
            height // 2 - 40 : height // 2 + 40,
            left + i * block : left + (i + 1) * block,
        ] = 255 if bit == "1" else 0
    return img


def frame_times(duration: float, source: Source) -> list[float]:
    """Clip times of the frames: at a constant rate, or with wobbling gaps."""
    if source.vfr:
        times = [
            k * VFR_GAP + VFR_WOBBLE * np.sin(0.9 * k)
            for k in range(int(duration / VFR_GAP))
        ]
        return [t for t in times if t < duration]
    return [
        source.video_lag + k / source.fps for k in range(int(duration * source.fps))
    ]


def write_clip(
    path: Path, frames: list[np.ndarray], source: Source, duration: float
) -> None:
    """Encode frames (already in coded orientation) with the source's timing quirks."""
    height, width = frames[0].shape[:2]
    shift = source.start + source.video_lag
    cmd = ["ffmpeg", "-v", "error", "-y", "-itsoffset", str(shift)]
    cmd += flags(
        f"-f rawvideo -pix_fmt bgr24 -s {width}x{height} -framerate {source.fps} -i -"
    )
    cmd += [
        "-itsoffset",
        str(source.start),
        *flags(f"-f lavfi -t {duration} -i anullsrc=r=48000:cl=stereo"),
    ]
    cmd += flags(
        "-map 0:v -map 1:a -c:v libx264 -crf 14 -bf 0 -pix_fmt yuv420p -c:a aac"
    )
    middle = path.with_name(path.stem + "_middle.mkv")
    done = subprocess.run(
        [*cmd, str(middle)],
        input=b"".join(f.tobytes() for f in frames),
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()
    retime = (
        ["-bsf:v", f"setts=ts='(N*{VFR_GAP}+{VFR_WOBBLE}*sin(0.9*N))/TB'"]
        if source.vfr
        else []
    )
    turn = flags(f"-display_rotation:v:0 {source.rotation}") if source.rotation else []
    run([*turn, "-i", str(middle), "-c", "copy", *retime, str(path)])
    middle.unlink()


def make_clip(
    root: Path,
    source: Source,
    offset: float,
    rate: float,
    nudge: float,
    duration: float,
) -> SyncedClip:
    """A clip file whose frames show clip.to_timeline of their own time."""
    clip = SyncedClip(
        id=source.name, contributor=source.name, original=root / (source.name + source.suffix), proxy=root / "p.mp4",
        duration=duration, offset=offset, rate=rate, nudge=nudge,
    )  # fmt: skip
    images = [
        frame_image(clip.to_timeline(t), source) for t in frame_times(duration, source)
    ]
    if source.rotation:  # stored sideways; the rotation tag makes players turn it back
        images = [
            np.ascontiguousarray(np.rot90(img, -1 if source.rotation == 90 else 1))
            for img in images
        ]
    write_clip(clip.original, images, source, duration)
    first = float(
        next(s for s in probe(clip.original)["streams"] if s["codec_type"] == "video")[
            "start_time"
        ]
    )
    assert first == pytest.approx(source.video_lag, abs=0.002), (
        "test clip was not written as designed"
    )
    return clip


def decode(video: Path) -> tuple[list[float], list[str]]:
    """Timeline time and band color read back from every frame of a rendered video."""

    def grab(vf: str) -> bytes:
        return run(["-i", str(video), "-an", "-vf", vf, *flags("-f rawvideo -")]).stdout

    strip = (
        np.frombuffer(grab("crop=1080:12:0:954,format=gray"), np.uint8)
        .reshape(-1, 12, WIDTH)
        .mean(axis=1)
    )
    band = np.frombuffer(
        grab("crop=8:8:536:36,scale=1:1:flags=area,format=rgb24"), np.uint8
    ).reshape(-1, 3)
    centers = (540 + (np.arange(BITS) - (BITS - 1) / 2) * 84.67).astype(
        int
    )  # block centers, portrait and landscape
    times = [
        ORIGIN
        + int(
            "".join("1" if row[c - 5 : c + 6].mean() > 127 else "0" for c in centers), 2
        )
        * UNIT
        for row in strip
    ]
    colors = [
        min(
            BANDS,
            key=lambda n: np.sum((np.array(BANDS[n][::-1], int) - px.astype(int)) ** 2),
        )
        for px in band
    ]
    return times, colors


def event_for(tmp_path: Path, clip: SyncedClip) -> Event:
    audio = tmp_path / "ref.wav"
    run([*flags("-f lavfi -i sine=f=330:d=20,volume=0.3 -ar 44100 -ac 1"), str(audio)])
    return Event(name="t", hashtag="#t", reference_audio=audio, clips=[clip])


def plan_for(segments: list[Segment], end: float) -> EditPlan:
    moment = Moment(
        start=segments[0].start, end=end, mood="calm", score=1, contributors=[]
    )
    return EditPlan(moment=moment, segments=segments, caption="")


@pytest.fixture(scope="module")
def scene(tmp_path_factory: pytest.TempPathFactory) -> dict:
    """Four clips with different offsets, drift, frame rates, rotation and start times; one plan."""
    root = tmp_path_factory.mktemp("scene")
    clips = [
        make_clip(root, Source("a", "red", landscape=True, fps=25), offset=8.0, rate=1.0, nudge=0.0, duration=7.0),
        make_clip(root, Source("b", "green", vfr=True, suffix=".mkv"), offset=9.4, rate=1.002, nudge=0.05, duration=6.0),
        make_clip(root, Source("c", "blue", rotation=90, start=5.0, video_lag=1 / 30), 9.0, 1.0, -0.1, 6.0),
        make_clip(root, Source("d", "yellow", landscape=True), offset=10.4, rate=1.0, nudge=0.0, duration=3.4),
    ]  # fmt: skip
    event = event_for(root, clips[0]).model_copy(update={"clips": clips})
    # (clip, start, transition, seconds): every kind once, so the cut frames are 0, 24, 48, 72, 96, 108, 120.
    steps = [
        ("a", 10.0, "cut", 0.0), ("b", 10.8, "crossfade", 0.4), ("c", 11.6, "flash", 0.3),
        ("a", 12.4, "zoom", 0.4), ("b", 13.2, "whip", 0.3), ("d", 13.6, "cut", 0.0),
    ]  # fmt: skip
    ends = [s[1] for s in steps[1:]] + [START + 4.0]
    segments = [
        Segment(
            clip_id=c,
            contributor=c,
            start=s,
            end=e,
            transition=Transition(kind=k, duration=d),
            score=1,
        )
        for (c, s, k, d), e in zip(steps, ends, strict=True)
    ]
    plan = plan_for(segments, START + 4.0)
    out = root / "out" / "video.mp4"
    render(event, plan, out)
    return {"event": event, "plan": plan, "out": out}


def test_output_format(scene: dict) -> None:
    info = video_info(scene["out"])
    assert (info.width, info.height) == (WIDTH, HEIGHT)
    assert info.fps == pytest.approx(FPS) and info.has_audio
    assert info.duration == pytest.approx(4.0, abs=0.05)
    video = next(
        s for s in probe(scene["out"])["streams"] if s["codec_type"] == "video"
    )
    assert (
        video["color_space"],
        video["color_transfer"],
        video["color_primaries"],
    ) == ("bt709",) * 3
    assert video["pix_fmt"] == "yuv420p" and video["sample_aspect_ratio"] == "1:1"


def test_every_frame_shows_its_own_timeline_time(scene: dict) -> None:
    parts, total = layout(scene["event"], scene["plan"])
    assert total == 120
    times, colors = decode(scene["out"])
    assert len(times) == total
    blending = set()
    for p in parts[1:]:
        if accent := accent_for(p.cut, p.segment.transition):
            blending |= set(range(p.cut - accent.before, p.cut + accent.after + 1))
        else:
            blending |= set(range(p.first, p.cut + p.head))
    colour_of = {"a": "red", "b": "green", "c": "blue", "d": "yellow"}
    for f in sorted(set(range(total)) - blending):
        part = next(p for p in parts if p.cut <= f < p.end)
        expected = min(
            START + f / FPS, part.clip.timeline_end - 1 / FPS
        )  # a clip that ends early holds its last frame
        assert abs(times[f] - expected) <= 1 / FPS, (
            f"frame {f}: shows {times[f]:.3f}, should show {expected:.3f}"
        )
        assert colors[f] == colour_of[part.clip.id]
    assert total - len(blending) > 60


def test_only_a_crossfade_overlaps_the_clips(scene: dict) -> None:
    parts, _ = layout(scene["event"], scene["plan"])
    for before, part in pairwise(parts):
        frames = transition_frames(part.segment)
        if part.segment.transition.kind == "crossfade":
            assert part.first + frames / 2 == part.cut and before.tail == frames / 2
        else:
            assert part.first == part.cut and before.tail == 0


def test_effects_change_the_picture_only_around_their_cut(scene: dict) -> None:
    # The flash is on frame 48. The gray background shows how bright the picture is.
    frames = read_frames(scene["out"], fps=FPS, long_side=64)
    level = frames[:, 45:55].mean(axis=(1, 2, 3))
    assert level[48] > level[40] + 60
    assert abs(level[60] - level[40]) < 3


def test_a_crossfade_staff_ask_for_needs_the_footage(scene: dict) -> None:
    event, plan = scene["event"], scene["plan"].model_copy(deep=True)
    for i, s in enumerate(plan.segments):
        s.slot = i
    # Clip d starts at 10.4 and ends at 13.8, so it covers the cut into it at 13.6.
    plan.style = Style(transitions={5: "crossfade"})
    assert styled(event, plan).segments[5].transition.kind == "crossfade"
    event = event.model_copy(deep=True)
    event.clips[3].offset = 13.6
    assert styled(event, plan).segments[5].transition.kind == "cut"


@pytest.mark.parametrize("template", TEMPLATES)
def test_every_template_renders(scene: dict, tmp_path: Path, template: str) -> None:
    """render() itself checks size, frame count and sound."""
    plan = scene["plan"].model_copy(deep=True)
    plan.beats = [START + k * 0.4 for k in range(11)]
    plan.drops = [12.4]
    plan.style = Style(template=template, title="Noapte bună, Cluj")
    render(scene["event"], plan, tmp_path / "out.mp4")
    frames = read_frames(tmp_path / "out.mp4", fps=FPS, long_side=320)
    if template == "cinema":
        assert frames[:, :60].max() < 40 and frames[:, 260:].max() < 40
        mono = frames[30, 120:200].astype(int)  # before the drop at frame 72
        assert np.abs(mono.max(axis=2) - mono.min(axis=2)).max() < 12


def test_the_audio_is_the_reference_at_minus_14_lufs(scene: dict) -> None:
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(scene["out"]),
        *flags("-af ebur128 -f null -"),
    ]
    done = subprocess.run(cmd, capture_output=True, check=False)
    integrated = float(done.stderr.decode().rsplit("I:", 1)[1].split("LUFS")[0])
    assert integrated == pytest.approx(-14.0, abs=1.0)


def test_layout_rounds_cuts_once_and_checks_the_plan(scene: dict) -> None:
    event, plan = scene["event"], scene["plan"]
    parts, total = layout(event, plan)
    assert [p.cut for p in parts] == [0, 24, 48, 72, 96, 108] and parts[-1].end == total
    assert (
        sum(p.end - p.cut for p in parts) == total
    )  # the segments tile the moment, with no rounding drift
    short = plan.model_copy(deep=True)
    short.segments[4].transition.duration = 1.0  # longer than its neighbour allows
    with pytest.raises(ValueError, match="longer than the segment"):
        layout(event, short)


def test_crop_follows_crop_x_and_stays_inside_the_frame(tmp_path: Path) -> None:
    folder = tmp_path / "Dana's clips (HD)"  # spaces and an apostrophe must not matter
    folder.mkdir()
    image = np.zeros((360, 640, 3), np.uint8)
    image[:, :213], image[:, 213:426], image[:, 426:] = (
        (0, 0, 255),
        (0, 255, 0),
        (255, 0, 0),
    )
    path = folder / "w's clip.mp4"
    write_clip(path, [image] * 30, Source("w", "red", landscape=True), 1.0)
    clip = SyncedClip(
        id="w",
        contributor="w",
        original=path,
        proxy=tmp_path / "p.mp4",
        duration=1.0,
        offset=0,
    )
    # the first and last would put the crop outside the frame, so it must be clamped
    xs = [0.0, 0.5, 1.0]
    segments = [
        Segment(
            clip_id="w",
            contributor="w",
            start=i / 3,
            end=(i + 1) / 3,
            crop_x=x,
            score=1,
        )
        for i, x in enumerate(xs)
    ]
    render(event_for(tmp_path, clip), plan_for(segments, 1.0), tmp_path / "crop.mp4")
    mean = run(
        [
            "-i",
            str(tmp_path / "crop.mp4"),
            *flags("-vf scale=1:1:flags=area -f rawvideo -pix_fmt bgr24 -"),
        ]
    ).stdout
    pixels = np.frombuffer(mean, np.uint8).reshape(-1, 3)
    assert [int(pixels[i].argmax()) for i in (5, 15, 25)] == [
        2,
        1,
        0,
    ]  # red, green, blue


def test_hdr_source_comes_out_as_tagged_sdr(tmp_path: Path) -> None:
    luma = np.full(
        (360, 640), 239, np.uint16
    )  # HLG signal 0.2 on the right, 0.75 on the left
    luma[:, :320] = 721
    chroma = np.full((180, 320), 512, np.uint16)
    frame = luma.astype("<u2").tobytes() + chroma.astype("<u2").tobytes() * 2
    raw = tmp_path / "raw.mp4"
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-y",
        *flags("-f rawvideo -pix_fmt yuv420p10le -s 640x360 -r 30 -i -"),
    ]
    cmd += [*flags("-c:v libx264 -preset ultrafast -pix_fmt yuv420p10le"), str(raw)]
    subprocess.run(cmd, input=frame * 30, check=True, capture_output=True)
    source = tmp_path / "hlg.mp4"
    tags = "h264_metadata=colour_primaries=9:transfer_characteristics=18:matrix_coefficients=9"
    run(["-i", str(raw), *flags("-c copy -bsf:v"), tags, str(source)])
    clip = SyncedClip(
        id="h",
        contributor="h",
        original=source,
        proxy=tmp_path / "p.mp4",
        duration=1.0,
        offset=0,
    )
    segment = Segment(clip_id="h", contributor="h", start=0, end=0.5, score=1)
    render(event_for(tmp_path, clip), plan_for([segment], 0.5), tmp_path / "out.mp4")
    gray = read_frames(tmp_path / "out.mp4", long_side=640).mean(axis=3)[
        2
    ]  # the HLG 0.75 half is at the left
    assert gray[:, :60].mean() > 150 and gray[:, -60:].mean() < 60
    make_proxy(source, tmp_path / "p.mp4")


def test_failures_raise_with_the_reason_and_leave_nothing_behind(
    scene: dict, tmp_path: Path
) -> None:
    event = scene["event"].model_copy(deep=True)
    event.clips[0].original = tmp_path / "missing.mp4"
    out = tmp_path / "x" / "v.mp4"
    before = set(Path(tempfile.gettempdir()).glob("settosocial_render_*"))
    with pytest.raises(MediaError, match=r"segment 0 \(clip a\).*missing.mp4"):
        render(event, scene["plan"], out)
    assert not out.exists()
    assert set(Path(tempfile.gettempdir()).glob("settosocial_render_*")) == before
