"""Check finished videos against the spec, independently of the pipeline's own checks.

Run: uv run --directory backend python -m tools.check_videos EVENT_JSON OUT_DIR [--timecode]
With --timecode (an event from simulate_event --timecode), also reads the timeline time painted
into every frame and compares it with where that frame should be.
"""

import argparse
import itertools
import json
import subprocess
from pathlib import Path

import numpy as np

from app.pipeline.models import MIN_SYNC_CONFIDENCE, EditPlan, Event, MusicAnalysis
from tools.simulate_event import CODE_BITS

FPS = 30


def probe(video: Path) -> dict:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-count_packets",
        "-show_streams",
        "-of",
        "json",
    ]
    return json.loads(
        subprocess.run([*command, video], check=True, capture_output=True).stdout
    )


def read_times(video: Path) -> list[float]:
    """The painted timeline time of every frame, from one averaged column."""
    raw = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(video),
            "-vf",
            "scale=1:1920:flags=area,format=gray",
        ]
        + ["-f", "rawvideo", "-"],
        check=True,
        capture_output=True,
    ).stdout
    times = []
    for column in np.frombuffer(raw, np.uint8).reshape(-1, 1920):
        centers = [
            int(1920 * (0.3 + 0.4 * (b + 0.5) / CODE_BITS)) for b in range(CODE_BITS)
        ]
        value = 0
        for center in centers:
            value = value << 1 | int(column[center] > 127)
        shift = value
        while shift := shift >> 1:
            value ^= shift
        times.append(value / 100)
    return times


def check(
    event: Event, music: MusicAnalysis, plan: EditPlan, video: Path, timecode: bool
) -> list:
    problems = []
    clips = {c.id: c for c in event.clips}
    moment, segments = plan.moment, plan.segments
    length = moment.end - moment.start
    streams = {s["codec_type"]: s for s in probe(video)["streams"]}
    picture, sound = streams["video"], streams["audio"]
    if (picture["width"], picture["height"]) != (1080, 1920):
        problems.append(f"size {picture['width']}x{picture['height']}")
    if picture["r_frame_rate"] != "30/1":
        problems.append(f"frame rate {picture['r_frame_rate']}")
    if int(picture["nb_read_packets"]) != round(length * FPS):
        problems.append(
            f"{picture['nb_read_packets']} frames, expected {round(length * FPS)}"
        )
    if abs(float(sound["duration"]) - length) > 0.05:
        problems.append(f"sound lasts {sound['duration']}, picture {length:.3f}")
    if not 15 <= length <= 30:
        problems.append(f"moment lasts {length:.2f} s")

    beats, inside = set(music.beats), [d.time for d in music.drops]
    cuts = [s.start for s in segments] + [segments[-1].end]
    problems += [f"cut at {c:.3f} is not on a beat" for c in cuts if c not in beats]
    problems += [
        f"no cut on the drop at {d:.2f}"
        for d in inside
        if moment.start < d < moment.end
        if d not in cuts
    ]
    for a, b in itertools.pairwise(segments):
        if a.end != b.start:
            problems.append(f"gap at {a.end:.3f}")
        if a.clip_id == b.clip_id:
            problems.append(f"{a.clip_id} twice in a row at {b.start:.2f}")
    for s in segments:
        clip = clips[s.clip_id]
        if clip.confidence < MIN_SYNC_CONFIDENCE:
            problems.append(f"badly synced {s.clip_id} used")
        if clip.timeline_start > s.start + 0.001 or clip.timeline_end < s.end - 0.001:
            problems.append(f"{s.clip_id} doesn't cover {s.start:.2f}-{s.end:.2f}")
    if len({s.contributor for s in segments}) < 3:
        problems.append("fewer than 3 authors")

    if timecode:
        blended = [
            (
                s.start - s.transition.duration / 2 - 0.05,
                s.start + s.transition.duration / 2 + 0.05,
            )
            for s in segments
            if s.transition.kind != "cut"
        ]
        expected = moment.start + np.arange(round(length * FPS)) / FPS
        errors = np.array(
            [
                t - e
                for t, e in zip(read_times(video), expected, strict=False)
                if not any(a < e < b for a, b in blended)
            ]
        )
        late = np.abs(errors) > 1 / FPS + 0.011
        print(
            f"  sync error: median {np.median(errors) * 1000:+.0f} ms, "
            f"worst {np.abs(errors).max() * 1000:.0f} ms, {late.sum()}/{len(errors)} over 1 frame"
        )
        # A variable-rate phone skips pictures, so a few frames can only show the last one.
        if late.mean() > 0.02 or np.abs(errors).max() > 0.15:
            problems.append(f"{late.sum()} frames more than 1 frame off")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--timecode", action="store_true")
    args = parser.parse_args()
    event = Event.model_validate_json(args.event.read_text(encoding="utf-8"))
    music = MusicAnalysis.model_validate_json(
        (args.out / "music.json").read_text(encoding="utf-8")
    )
    failed = False
    plans = sorted(args.out.glob("plan_*.json"))
    for path in plans:
        plan = EditPlan.model_validate_json(path.read_text(encoding="utf-8"))
        video = args.out / path.name.replace("plan", "video").replace(".json", ".mp4")
        m = plan.moment
        print(
            f"{video.name}: {m.start:.2f}-{m.end:.2f} {m.mood}, drop {m.drop}, {m.song}"
        )
        for s in plan.segments:
            print(
                f"  {s.start:7.2f} {s.end - s.start:5.2f}s {s.transition.kind:9} {s.clip_id:12}"
                f" {s.score:.2f} {', '.join(s.reasons)}"
            )
        problems = check(event, music, plan, video, args.timecode)
        failed |= bool(problems)
        print("  " + ("\n  ".join(f"PROBLEM: {p}" for p in problems) or "ok"))
    raise SystemExit(failed or not plans)


if __name__ == "__main__":
    main()
