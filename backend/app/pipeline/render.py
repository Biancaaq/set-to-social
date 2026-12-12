"""Step 5: turn an edit plan into a finished 1080x1920, 30 fps MP4 with the reference audio.

Timing rules (see docs/EDIT_PIPELINE.md section 5):
- cut times become output frames once, as round((t - moment.start) * FPS), never per segment
- source frames are never counted, only times: output frame f shows the original at
  clip.to_clip(moment.start + f / FPS), with the nearest source picture
- clip time 0 is the file's container start, so audio and picture share one clock
- a transition of D frames sits centered on the cut: the earlier segment runs b frames past
  the cut, the later one starts a frames before it (a + b = D), and they overlap

Each segment is rendered from its original to an intermediate file with exactly the frames it
needs, then one pass joins them (xfade for transitions, concat for hard cuts) and encodes.
"""

import json
import logging
import math
import shutil
import tempfile
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from app.pipeline.media import (
    BT709_TAGS,
    MediaError,
    flags,
    has_nvenc,
    probe,
    run,
    to_sdr_filter,
    video_info,
)
from app.pipeline.models import EditPlan, Event, Segment, SyncedClip

log = logging.getLogger(__name__)

FPS = 30
WIDTH, HEIGHT = 1080, 1920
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
XFADE = {
    "crossfade": "fade",
    "flash": "fadewhite",
    "zoom": "zoomin",
    "whip": "slideleft",
}
WHIP_BLUR = (12, 40, 12)  # horizontal blur sigma over the three thirds of a whip
NVENC = "-c:v h264_nvenc -preset p6 -tune hq -rc vbr -cq 19 -b:v 0 -spatial-aq 1 -profile:v high"
X264 = "-c:v libx264 -preset slow -crf 18 -profile:v high"
INTERMEDIATE = "-c:v libx264 -preset veryfast -crf 12 -bf 0 -pix_fmt yuv420p"


@dataclass
class Part:
    """One segment as rendered: the output frames it covers, with its transition handles."""

    clip: SyncedClip
    segment: Segment
    cut: int  # output frame where the segment starts
    end: int  # output frame where it ends
    head: int  # frames before `cut` that belong to the transition into this segment
    tail: int  # frames after `end` that belong to the transition out of it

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
    parts = []
    for i, seg in enumerate(segments):
        if seg.clip_id not in clips:
            raise ValueError(f"segment {i} uses unknown clip {seg.clip_id}")
        head, tail = into[i] // 2, into[i + 1] - into[i + 1] // 2
        if into[i] - head + into[i + 1] // 2 > lengths[i]:
            raise ValueError(
                f"transitions around segment {i} are longer than the segment"
            )
        parts.append(Part(clips[seg.clip_id], seg, cuts[i], cuts[i + 1], head, tail))
    return parts, total


def crop_filter(sar: float, crop_x: float) -> str:
    """Crop to 9:16 around crop_x (share of the width), clamped to the frame, pixels made square.

    Footage wider than 9:16 is cropped at the sides, narrower footage at top and bottom.
    """
    fix_sar = "scale='trunc(iw*sar/2)*2':ih,setsar=1," if abs(sar - 1) > 1e-3 else ""
    width = "min(iw,trunc(ih*9/16/2)*2)"
    height = "min(ih,trunc(iw*16/9/2)*2)"
    x = f"trunc(min(max(iw*{crop_x:.5f}-out_w/2,0),iw-out_w)/2)*2"
    y = "trunc((ih-out_h)/2/2)*2"
    return f"{fix_sar}crop=w='{width}':h='{height}':x='{x}':y='{y}'"


def render_part(part: Part, moment_start: float, out: Path) -> None:
    """Render one segment from the original into a file of exactly part.count frames."""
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
        crop_filter(info.sar, part.segment.crop_x),
        to_sdr_filter(info, f"{WIDTH}:{HEIGHT}"),
        "setsar=1",
    ]
    run(
        ["-ss", f"{seek:.6f}", "-i", str(clip.original), *flags("-map 0:v:0 -an"), "-vf", ",".join(chain),
         "-frames:v", str(part.count), *flags("-fps_mode passthrough"), *flags(INTERMEDIATE), *BT709_TAGS, str(out)]
    )  # fmt: skip


def join_graph(parts: list[Part]) -> str:
    """Filter graph that joins the segment files: hard cuts by concat, the rest by xfade."""
    # setpts=N gives every stage exact frame times, which xfade offsets are calculated from.
    reset = f"settb=1/{FPS},setpts=N"
    lines = [f"[{i}:v]{reset},format=yuv420p,setsar=1[s{i}]" for i in range(len(parts))]
    current = "s0"
    for i in range(1, len(parts)):
        kind = parts[i].segment.transition.kind
        frames = transition_frames(parts[i].segment)
        label = f"j{i}"
        if frames == 0:
            lines.append(f"[{current}][s{i}]concat=n=2:v=1:a=0,{reset}[{label}]")
        else:
            # The stream so far ends with the earlier part's tail, so the overlap starts where this part does.
            first = parts[i].first
            xfade = f"xfade=transition={XFADE[kind]}:duration={frames / FPS:.6f}:offset={first / FPS:.6f}"
            blur = ""
            if kind == "whip":
                for k, sigma in enumerate(WHIP_BLUR):
                    t0, t1 = (
                        (first + k * frames / 3) / FPS,
                        (first + (k + 1) * frames / 3) / FPS,
                    )
                    blur += f",gblur=sigma={sigma}:sigmaV=0:steps=2:enable='between(t,{t0:.6f},{t1:.6f})'"
            lines.append(f"[{current}][s{i}]{xfade},{reset}{blur}[{label}]")
        current = label
    lines.append(f"[{current}]null[out]")
    return ";\n".join(lines)


def encode_video(
    files: list[Path], parts: list[Part], total: int, graph: Path, out: Path
) -> None:
    """Join the segments and encode the final picture: on NVENC if it works, else on the CPU."""
    graph.write_text(
        join_graph(parts), encoding="utf-8"
    )  # a file: 30 inputs would be a long command
    common = [x for f in files for x in ("-i", str(f))]
    common += [
        "-/filter_complex",
        str(graph),
        *flags(f"-map [out] -frames:v {total} -r {FPS} -fps_mode cfr -an"),
    ]
    common += [*flags("-pix_fmt yuv420p"), *BT709_TAGS]
    if has_nvenc():
        try:
            run([*common, *flags(NVENC), str(out)])
            return
        except MediaError as exc:
            log.warning("NVENC failed, encoding on the CPU: %s", exc)
    run([*common, *flags(X264), str(out)])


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


def render(event: Event, plan: EditPlan, output: Path) -> None:
    """Render `plan` to `output` from the HD originals. Raises if the result isn't as promised."""
    parts, total = layout(event, plan)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="settosocial_render_") as name:
        tmp = Path(name)
        files = [tmp / f"segment_{i:03d}.mp4" for i in range(len(parts))]
        for i, (part, file) in enumerate(zip(parts, files, strict=True)):
            try:
                render_part(part, plan.moment.start, file)
            except MediaError as exc:
                raise MediaError(f"segment {i} (clip {part.clip.id}): {exc}") from exc
        encode_video(files, parts, total, tmp / "join.txt", tmp / "video.mp4")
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
