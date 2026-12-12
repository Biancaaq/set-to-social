"""Run the whole pipeline: python -m app.pipeline.run event.json out_dir [--count 3]

Writes music.json, scores/<clip id>.json, plan_N.json and video_N.mp4 into out_dir. Music and
scores are reused while their source file is not newer, so only moments, plans and renders
repeat when something changes.
"""

import argparse
import sys
import time
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from pydantic import BaseModel

from app.pipeline.media import make_proxy
from app.pipeline.models import ClipAnalysis, Event, MusicAnalysis
from app.pipeline.moments import find_moments
from app.pipeline.music import analyze_music
from app.pipeline.planner import build_plan
from app.pipeline.render import render
from app.pipeline.scorers import analyze_clip


def load_event(path: Path) -> Event:
    """Read event.json; relative file paths in it are relative to the file."""
    event = Event.model_validate_json(path.read_text(encoding="utf-8"))
    base = path.resolve().parent
    event.reference_audio = base / event.reference_audio
    for clip in event.clips:
        clip.original = base / clip.original
        clip.proxy = base / clip.proxy
    return event


@contextmanager
def timed(label: str):
    """Print how long the block took (not if it raised)."""
    start = time.perf_counter()
    yield
    print(f"{label}: {time.perf_counter() - start:.1f} s", flush=True)


def fresh(cache: Path, *sources: Path) -> bool:
    """True if the cached file exists and no source is newer."""
    return cache.is_file() and all(
        cache.stat().st_mtime >= s.stat().st_mtime for s in sources
    )


def cached[T: BaseModel](
    model: type[T], cache: Path, sources: list[Path], make: Callable[[], T]
) -> T:
    """Load `cache` if it is fresh and readable, else compute it with `make` and store it."""
    if fresh(cache, *sources):
        try:
            return model.model_validate_json(cache.read_text(encoding="utf-8"))
        except ValueError:
            pass  # damaged cache: recompute
    result = make()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(result.model_dump_json(indent=1), encoding="utf-8")
    return result


def analyze_clips(event: Event, out: Path) -> dict[str, ClipAnalysis]:
    """Proxy and scores of every clip. A clip that fails is reported and left out."""
    analyses: dict[str, ClipAnalysis] = {}
    for clip in event.clips:
        try:
            with timed(f"clip {clip.id}"):
                if not fresh(
                    clip.proxy, clip.original
                ):  # missing or older than the original
                    make_proxy(clip.original, clip.proxy)
                scores = out / "scores" / f"{clip.id}.json"
                analyses[clip.id] = cached(
                    ClipAnalysis, scores, [clip.proxy], lambda c=clip: analyze_clip(c)
                )
        except Exception as exc:  # noqa: BLE001 - one broken clip must not stop the others
            print(f"clip {clip.id} skipped: {exc}", file=sys.stderr, flush=True)
    return analyses


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Turn an event's synced clips into beat-cut videos."
    )
    parser.add_argument("event", type=Path, help="event.json")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--count", type=int, default=3, help="number of videos")
    args = parser.parse_args(argv)

    event = load_event(args.event)
    out: Path = args.out_dir
    out.mkdir(parents=True, exist_ok=True)

    starts = sorted(item.start for item in event.setlist)
    with timed("music"):
        music = cached(
            MusicAnalysis,
            out / "music.json",
            [event.reference_audio, args.event],  # the setlist is in event.json
            lambda: analyze_music(event.reference_audio, starts),
        )
    for old in [*out.glob("plan_*.json"), *out.glob("video_*.mp4")]:
        old.unlink()  # never mix this run with an earlier one
    analyses = analyze_clips(event, out)
    event = event.model_copy(
        update={"clips": [c for c in event.clips if c.id in analyses]}
    )
    if not event.clips:
        print("no clip could be analyzed", file=sys.stderr)
        return 1

    with timed("moments"):
        moments = find_moments(event, music, analyses, args.count)
    if not moments:
        print("no moment has enough cameras", file=sys.stderr)
        return 1
    made = 0
    for number, moment in enumerate(moments, 1):
        try:
            with timed(f"video {number}"):
                plan = build_plan(event, music, analyses, moment)
                (out / f"plan_{number}.json").write_text(
                    plan.model_dump_json(indent=1), encoding="utf-8"
                )
                render(event, plan, out / f"video_{number}.mp4")
            made += 1
        except Exception as exc:  # noqa: BLE001 - the other videos are still worth rendering
            print(f"video {number} failed: {exc}", file=sys.stderr, flush=True)
    return 0 if made else 1


if __name__ == "__main__":
    sys.exit(main())
