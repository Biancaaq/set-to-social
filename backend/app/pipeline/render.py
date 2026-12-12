"""Step 5: turn an edit plan into a finished 1080x1920, 30 fps MP4 with the reference audio.

Timing rules (see docs/EDIT_PIPELINE.md section 5):
- cut times become output frames once, as round((t - moment.start) * FPS), never per segment
- source frames are never counted, only times: output frame f shows the original at
  clip.to_clip(moment.start + f / FPS), with the nearest source picture
- clip time 0 is the file's container start, so audio and picture share one clock
- a crossfade of D frames sits centered on the cut: the earlier segment runs b frames past
  the cut, the later one starts a frames before it (a + b = D), and they overlap
- every other transition is a hard cut on its frame, with an effect around it

ffmpeg decodes each segment from its original to exactly the raw frames it needs, the compositor
here puts effects, look and title on them (effects.py, directed by templates.py), and another
ffmpeg encodes the result.
"""

import json
import logging
import math
import shutil
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import numpy as np

from app.pipeline.effects import INTROS, apply_accent, crossfade, grade
from app.pipeline.media import (
    BT709_TAGS,
    EncodeError,
    MediaError,
    decode_frames,
    encode_frames,
    flags,
    has_nvenc,
    probe,
    run,
    to_sdr_filter,
    video_info,
)
from app.pipeline.models import EditPlan, Event, Segment, SyncedClip, Transition
from app.pipeline.templates import FPS, Direction, direct, template_of, transitions

log = logging.getLogger(__name__)

WIDTH, HEIGHT = 1080, 1920
FLAGS = "accurate_rnd+full_chroma_int"  # of the conversions to and from RGB
WINDOW_HEIGHT = 608  # of the cinema layout: 16:9 at full width
# The window's width changes from shot to shot, as in the reference: 16:9 and 4:3.
WINDOW_WIDTHS = (WIDTH, WIDTH, 810)
TARGET_LUFS = -14.0
PEAK_LIMIT_DB = -1.5  # a margin for AAC to overshoot the -1 dBTP that platforms want
FADE_IN, FADE_OUT = 0.01, 0.3
MAX_GAIN_DB = 20.0
SAMPLE_RATE = 48000
PRE_ROLL = (
    0.5  # seconds decoded before a segment, so the nearest frame to its start exists
)
DURATION_TOLERANCE = 1 / FPS  # video length, in seconds
AV_TOLERANCE = 0.06  # audio against video length; one AAC frame is 21 ms
H264_VUI = (
    "h264_metadata=colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1"
)
NVENC = "-c:v h264_nvenc -preset p6 -tune hq -rc vbr -cq 19 -b:v 0 -spatial-aq 1 -profile:v high"
X264 = "-c:v libx264 -preset slow -crf 18 -profile:v high"


@dataclass
class Part:
    """One segment as rendered: the output frames it covers, with its transition handles."""

    clip: SyncedClip
    segment: Segment
    cut: int  # output frame where the segment starts
    end: int  # output frame where it ends
    head: int  # frames before `cut` that overlap the segment before (crossfade)
    tail: int  # frames after `end` that overlap the next one

    @property
    def first(self) -> int:
        return self.cut - self.head

    @property
    def count(self) -> int:
        return self.end + self.tail - self.first


def transition_frames(segment: Segment) -> int:
    """Length of the transition into a segment in frames, even so that it centers exactly."""
    if segment.transition.kind == "cut":
        return 0
    return 2 * round(segment.transition.duration * FPS / 2)


def layout(event: Event, plan: EditPlan) -> tuple[list[Part], int]:
    """Frame positions of every segment, and the total frame count."""
    start = plan.moment.start
    total = round((plan.moment.end - start) * FPS)
    clips = {c.id: c for c in event.clips}
    segments = plan.segments
    if not segments:
        raise ValueError("edit plan has no segments")
    cuts = [0] + [round((s.start - start) * FPS) for s in segments[1:]] + [total]
    lengths = [b - a for a, b in pairwise(cuts)]
    if min(lengths) < 1:
        raise ValueError("a segment is shorter than one frame")
    into = (
        [0] + [transition_frames(s) for s in segments[1:]] + [0]
    )  # into[i]: before segment i
    overlaps = [
        n if s.transition.kind == "crossfade" else 0
        for n, s in zip(into[:-1], segments, strict=True)
    ] + [0]
    parts = []
    for i, seg in enumerate(segments):
        if seg.clip_id not in clips:
            raise ValueError(f"segment {i} uses unknown clip {seg.clip_id}")
        head, tail = overlaps[i] // 2, overlaps[i + 1] - overlaps[i + 1] // 2
        if into[i] - into[i] // 2 + into[i + 1] // 2 > lengths[i]:
            raise ValueError(
                f"transitions around segment {i} are longer than the segment"
            )
        parts.append(Part(clips[seg.clip_id], seg, cuts[i], cuts[i + 1], head, tail))
    return parts, total


def crop_filter(sar: float, crop_x: float, shape: str = "9/16") -> str:
    """Crop to `shape` around crop_x (share of the width), clamped to the frame, pixels made square.

    Wider footage is cropped at the sides, narrower footage at top and bottom.
    """
    fix_sar = "scale='trunc(iw*sar/2)*2':ih,setsar=1," if abs(sar - 1) > 1e-3 else ""
    width = f"min(iw,trunc(ih*{shape}/2)*2)"
    height = f"min(ih,trunc(iw/({shape})/2)*2)"
    x = f"trunc(min(max(iw*{crop_x:.5f}-out_w/2,0),iw-out_w)/2)*2"
    y = "trunc((ih-out_h)/2/2)*2"
    return f"{fix_sar}crop=w='{width}':h='{height}':x='{x}':y='{y}'"


def read_part(
    part: Part, moment_start: float, width: int, height: int
) -> Iterator[np.ndarray]:
    """Exactly part.count frames of one segment from the original, cropped to the given size."""
    clip = part.clip
    info = video_info(clip.original)
    wanted = clip.to_clip(
        moment_start + part.first / FPS
    )  # clip time of the part's first frame
    if wanted > info.duration:
        raise MediaError(
            f"starts at {wanted:.2f} s, after the clip ends ({info.duration:.2f} s)"
        )
    seek = max(0.0, wanted - PRE_ROLL)
    lead = wanted - seek  # clip seconds decoded before the first wanted frame
    # Time in the segment is timeline seconds: clip seconds times `rate`. Earlier frames get
    # negative times and are dropped, but the fps filter can pick the one nearest to time 0.
    # A clip that ends early repeats its last frame.
    chain = [
        f"setpts='(PTS*TB-{lead:.6f})*{clip.rate:.9f}/TB'",
        f"fps={FPS}:start_time=0:round=near",
        "tpad=stop=-1:stop_mode=clone",
        crop_filter(info.sar, part.segment.crop_x, f"{width}/{height}"),
        to_sdr_filter(info, f"{width}:{height}"),
        "setsar=1",
        f"scale=in_color_matrix=bt709:in_range=tv:out_range=pc:flags={FLAGS}",
        "format=bgr24",
    ]
    command = [
        "-ss",
        f"{seek:.6f}",
        "-i",
        str(clip.original),
        *flags("-map 0:v:0 -an"),
        "-vf",
        ",".join(chain),
    ]
    command += [
        "-frames:v",
        str(part.count),
        *flags("-fps_mode passthrough -f rawvideo -"),
    ]
    made = 0
    for frame in decode_frames(command, width, height):
        made += 1
        yield frame
    if made != part.count:
        raise MediaError(f"only {made} of {part.count} frames could be decoded")


def join(
    parts: list[Part], moment_start: float, width: int, height: int
) -> Iterator[tuple[int, np.ndarray]]:
    """Every output frame in order, with the number of its segment. Crossfades are blended."""
    waiting: list[np.ndarray] = []  # the overlap's frames of the segment before
    for i, part in enumerate(parts):
        overlap, waiting = waiting, []
        keep = part.count - (part.tail + parts[i + 1].head if i + 1 < len(parts) else 0)
        try:
            for n, frame in enumerate(read_part(part, moment_start, width, height)):
                if n < len(overlap):
                    share = (n + 1) / (len(overlap) + 1)
                    frame = crossfade(overlap[n], frame, share)
                if n < keep:
                    yield i, frame
                else:
                    waiting.append(frame)
        except MediaError as exc:
            raise MediaError(f"segment {i} (clip {part.clip.id}): {exc}") from exc


def compose(
    parts: list[Part], moment_start: float, direction: Direction
) -> Iterator[np.ndarray]:
    """The finished frames: look, effects, opening, layout, then the title over everything."""
    width, height = WIDTH, WINDOW_HEIGHT if direction.cinema else HEIGHT
    for f, (i, frame) in enumerate(join(parts, moment_start, width, height)):
        frame = grade(frame, "mono" if f in direction.mono else direction.look)
        if accent := direction.accent_at(f):
            frame = apply_accent(frame, accent, f, direction.intensity)
        if direction.intro:
            frame = INTROS[direction.intro](frame, f)
        if direction.cinema:
            canvas = np.zeros((HEIGHT, WIDTH, 3), np.uint8)
            top = (HEIGHT - WINDOW_HEIGHT) // 2
            shown = WINDOW_WIDTHS[i % len(WINDOW_WIDTHS)]
            left = (WIDTH - shown) // 2
            canvas[top : top + WINDOW_HEIGHT, left : left + shown] = frame[
                :, left : left + shown
            ]
            frame = canvas
        if direction.title:
            direction.title.draw(frame, direction.title_opacity(f))
        yield frame


def encode_video(
    parts: list[Part], moment_start: float, direction: Direction, total: int, out: Path
) -> None:
    """Compose and encode the picture: on NVENC if it works, else on the CPU."""
    common = [
        *flags(f"-f rawvideo -pix_fmt bgr24 -s {WIDTH}x{HEIGHT} -framerate {FPS} -i -"),
        "-vf",
        f"scale=in_range=pc:out_range=tv:out_color_matrix=bt709:flags={FLAGS},format=yuv420p,setsar=1",
        *flags(f"-frames:v {total} -r {FPS} -fps_mode cfr -an"),
        *BT709_TAGS,
    ]
    if has_nvenc():
        try:
            encode_frames(
                compose(parts, moment_start, direction),
                [*common, *flags(NVENC), str(out)],
            )
            return
        except EncodeError as exc:
            log.warning("NVENC failed, encoding on the CPU: %s", exc)
    encode_frames(
        compose(parts, moment_start, direction), [*common, *flags(X264), str(out)]
    )


def measure_gain(reference: Path, start: float, duration: float) -> float:
    """Gain in dB that brings the excerpt to TARGET_LUFS (integrated loudness)."""
    loudnorm = f"loudnorm=I={TARGET_LUFS}:TP=-1:LRA=11:print_format=json"
    done = run(
        ["-ss", f"{start:.6f}", "-t", f"{duration:.6f}", "-i", str(reference), "-vn",
         "-af", f"aresample={SAMPLE_RATE},{loudnorm}", "-f", "null", "-"],
        loglevel="info",
    )  # fmt: skip
    text = done.stderr.decode("utf-8", "replace")
    measured = float(
        json.loads(text[text.rindex("{") : text.rindex("}") + 1])["input_i"]
    )
    if not math.isfinite(measured) or measured < -70:  # silence: nothing to scale up
        return 0.0
    return min(MAX_GAIN_DB, TARGET_LUFS - measured)


def encode_audio(reference: Path, start: float, duration: float, out: Path) -> None:
    """Reference audio from `start` for exactly `duration`: -14 LUFS, short fades, 48 kHz AAC.

    One fixed gain plus a peak limiter keeps loudness without the pumping of dynamic normalizing.
    """
    limit = 10 ** (PEAK_LIMIT_DB / 20)
    chain = [
        f"aresample={SAMPLE_RATE}",
        f"volume={measure_gain(reference, start, duration):.3f}dB",
        f"alimiter=limit={limit:.4f}:attack=5:release=100:level=disabled",
        f"afade=t=in:d={FADE_IN}",
        f"afade=t=out:st={duration - FADE_OUT:.6f}:d={FADE_OUT}",
        f"apad=whole_dur={duration:.6f}",
    ]
    run(
        ["-ss", f"{start:.6f}", "-t", f"{duration:.6f}", "-i", str(reference), "-vn", "-af", ",".join(chain),
         "-t", f"{duration:.6f}", *flags(f"-ar {SAMPLE_RATE} -ac 2 -c:a aac -b:a 192k"), str(out)]
    )  # fmt: skip


def check_output(path: Path, frames: int) -> None:
    """Raise MediaError unless the file is 1080x1920, 30 fps, `frames` long, with matching sound."""
    streams = probe(path, count_packets=True)["streams"]
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if video is None or audio is None:
        raise MediaError(f"{path} lacks a video or an audio stream")
    num, den = video["avg_frame_rate"].split("/")
    video_seconds, audio_seconds = float(video["duration"]), float(audio["duration"])
    expected = frames / FPS
    checks = [
        (
            (video["width"], video["height"]) == (WIDTH, HEIGHT),
            f"size {video['width']}x{video['height']}",
        ),
        (
            abs(float(num) / float(den) - FPS) < 0.01,
            f"frame rate {video['avg_frame_rate']}",
        ),
        (
            int(video["nb_read_packets"]) == frames,
            f"{video['nb_read_packets']} frames, not {frames}",
        ),
        (
            abs(video_seconds - expected) <= DURATION_TOLERANCE,
            f"video {video_seconds:.3f} s, not {expected:.3f}",
        ),
        (
            abs(audio_seconds - video_seconds) <= AV_TOLERANCE,
            f"audio {audio_seconds:.3f} s, video {video_seconds:.3f}",
        ),
    ]
    problems = [what for ok, what in checks if not ok]
    if problems:
        raise MediaError(f"rendered file is wrong: {'; '.join(problems)}")


def styled(event: Event, plan: EditPlan) -> EditPlan:
    """The plan with its template's transitions on the segments.

    A crossfade that staff or a template ask for needs footage past the cut from both clips.
    The planner only checked that for its own, so without the footage it stays a hard cut.
    """
    if not plan.segments:
        raise ValueError("edit plan has no segments")
    template_of(plan)  # an unknown template fails before anything is decoded
    clips = {c.id: c for c in event.clips}
    segments = [
        s.model_copy(update={"transition": t})
        for s, t in zip(plan.segments, transitions(plan), strict=True)
    ]
    for before, after in pairwise(segments):
        if after.transition.kind != "crossfade" or not {
            before.clip_id,
            after.clip_id,
        } <= set(clips):
            continue
        half = after.transition.duration / 2
        if (
            clips[before.clip_id].timeline_end < before.end + half - 1e-6
            or clips[after.clip_id].timeline_start > after.start - half + 1e-6
        ):
            after.transition = Transition()
    return plan.model_copy(update={"segments": segments})


def render(event: Event, plan: EditPlan, output: Path) -> None:
    """Render `plan` to `output` from the HD originals. Raises if the result isn't as promised."""
    plan = styled(event, plan)
    parts, total = layout(event, plan)
    direction = direct(plan, event.name, WIDTH, HEIGHT)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="settosocial_render_") as name:
        tmp = Path(name)
        encode_video(parts, plan.moment.start, direction, total, tmp / "video.mp4")
        encode_audio(
            Path(event.reference_audio),
            plan.moment.start,
            total / FPS,
            tmp / "audio.m4a",
        )
        mux = [
            "-i",
            str(tmp / "video.mp4"),
            "-i",
            str(tmp / "audio.m4a"),
            *flags("-map 0:v -map 1:a -c copy"),
        ]
        run(
            [
                *mux,
                "-bsf:v",
                H264_VUI,
                *flags("-movflags +faststart"),
                str(tmp / "final.mp4"),
            ]
        )
        check_output(tmp / "final.mp4", total)
        shutil.move(tmp / "final.mp4", output)
