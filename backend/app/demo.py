"""What demo mode shows instead of making a video from the choice (see the local development entry point).

Whatever staff choose, they get the event's one pre-made video, after a wait that walks
through the steps. The segments offered for choosing come from many moments of the
clips, so they don't have to have filmed the same one.

Nothing is rendered for it: the video shown is one that already exists, preferably the
event's own (see premade). `python -m app.demo <hashtag>` makes an event one ahead of
time, in <data>/demo/<event id>/: the automatic video, or a montage of the clips when
no moment was filmed by two of them.
"""

import itertools
import json
import shutil
import sqlite3
import sys
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from app import db, edit
from app.pipeline.media import flags, run
from app.pipeline.models import (
    WEIGHTS,
    EditPlan,
    Event,
    Moment,
    Segment,
    SyncedClip,
    Window,
)
from app.pipeline.music import analyze_music
from app.pipeline.planner import caption, window_value
from app.pipeline.render import render
from app.pipeline.run import analyze_clips
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.report import reference_file

# The wait before the video is shown: what it says, and for how many seconds. 10 in all.
STEPS = (
    ("Syncing the clips", 3),
    ("Processing the footage", 3),
    ("Cutting to the beat", 2),
    ("Rendering the final video", 2),
)

SLOTS = 8  # segments to choose
SLOT_SECONDS = 3.0
PER_SLOT = 3  # options offered for each

MONTAGE_SECONDS = 24.0
BEATS_PER_SHOT = 4
FALLBACK_SHOT = 2.0  # used when the music has no clear beat
MOOD = "energetic"


def plan_video(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
) -> dict:
    """Segments to choose from, spread over all the clips. Same shape as edit.plan_video."""
    clips = [r for r in rows if (r["duration_s"] or 0) >= SLOT_SECONDS]
    if not clips:
        raise edit.CannotMakeVideo("None of the clips is long enough.")
    candidates = []
    for slot in range(SLOTS):
        offered: set[str] = set()
        for option in range(PER_SLOT):
            turn = option * SLOTS + slot
            row = clips[turn % len(clips)]
            if row["id"] in offered:
                continue
            offered.add(row["id"])
            # A clip used again shows a later part of itself.
            spare = row["duration_s"] - SLOT_SECONDS
            start = spare * ((0.35 + 0.3 * (turn // len(clips))) % 1.0)
            candidates.append(
                {
                    "slot": slot,
                    "clip_id": row["id"],
                    "contributor": edit.camera(row, use_demo=True),
                    "start": slot * SLOT_SECONDS,
                    "end": (slot + 1) * SLOT_SECONDS,
                    "clip_start": start,
                    "clip_end": start + SLOT_SECONDS,
                    "crop_x": 0.5,
                    "transition": {"kind": "cut", "duration": 0.0},
                    "is_drop": False,
                    "score": 0.9 - 0.1 * option,
                    "reasons": [],
                    "suggested": option == 0,
                }
            )
    return {
        "reference_clip": clips[0]["id"],
        "moment": {
            "start": 0.0,
            "end": SLOTS * SLOT_SECONDS,
            "mood": MOOD,
            "score": 0.0,
            "contributors": [],
        },
        "slots": SLOTS,
        "candidates": candidates,
    }


def make_video(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
    mode: str = "auto",
) -> dict:
    """Waits through STEPS, then gives the pre-made video as this one."""
    for text, seconds in STEPS:
        stage(text)
        time.sleep(seconds)
    video, details = premade(event, storage)
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(video, folder / "video.mp4")
    return {**details, "mode": mode}


def render_chosen(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
    plan: dict,
    picks: list,
    mode: str = "manual",
) -> dict:
    """The same video whatever was picked."""
    return make_video(event, rows, storage, folder, stage, mode)


def premade(event: sqlite3.Row, storage: LocalStorage) -> tuple[Path, dict]:
    """A video that already exists and what is in it: the one made ahead for the event,
    else its latest, else another event's."""
    root = data_dir()
    with closing(db.connect(root / "app.db")) as conn:
        events = dict(conn.execute("SELECT id, hashtag FROM events").fetchall())
        done = conn.execute(
            """
            SELECT event_id, video_key, details FROM renders WHERE status = 'done'
            ORDER BY event_id = ? DESC, id DESC
            """,
            (event["id"],),
        ).fetchall()
    ahead = sorted(events, key=lambda i: i != event["id"])
    found = [
        (
            i,
            root / "demo" / str(i) / "video.mp4",
            root / "demo" / str(i) / "details.json",
        )
        for i in ahead
    ]
    ready = [
        (i, video, saved.read_text(encoding="utf-8"))
        for i, video, saved in found
        if video.is_file() and saved.is_file()
    ]
    rendered = [
        (r["event_id"], storage.path(r["video_key"]), r["details"])
        for r in done
        if storage.path(r["video_key"]).is_file()
    ]
    own = [v for v in ready + rendered if v[0] == event["id"]]
    if not (ready or rendered):
        raise edit.CannotMakeVideo("There is no rendered video to show yet.")
    source, video, text = (own or ready or rendered)[0]
    details = json.loads(text)
    # The caption of a borrowed video names this event, not the one it was made for.
    details["caption"] = details["caption"].replace(
        f"#{events[source]}", f"#{event['hashtag']}"
    )
    return video, details


def build(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    stage: Callable[[str], None],
) -> tuple[Path, dict]:
    """Renders the event's video ahead of the demo, if it isn't there yet."""
    folder = data_dir() / "demo" / str(event["id"])
    video, saved = folder / "video.mp4", folder / "details.json"
    if video.is_file() and saved.is_file():
        return video, json.loads(saved.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    try:
        details = edit.make_video(event, rows, storage, folder, stage)
    except edit.CannotMakeVideo:
        details = montage(event, rows, storage, folder, stage)
    saved.write_text(json.dumps(details), encoding="utf-8")
    return video, details


def picture_value(window: Window) -> float:
    """How good one second of footage looks. Haze and smoke score well on light and
    movement, so sharpness counts again."""
    scores = {n: s.value for n, s in window.scores.items() if n in WEIGHTS}
    return window_value(scores, MOOD)[0] * scores.get("sharpness", 0.5)


def montage(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
) -> dict:
    """The best moment of each of many clips, cut on the beat over one soundtrack: the
    soundboard recording, or else the longest clip's sound."""
    rows = [r for r in rows if r["duration_s"]]
    source = reference_file(data_dir(), event["id"])
    if not source.is_file():
        with_sound = [r for r in rows if r["audio_key"]]
        if not with_sound:
            raise edit.CannotMakeVideo("None of the clips has sound.")
        longest = max(with_sound, key=lambda r: r["duration_s"])
        source = storage.path(longest["storage_key"])
    reference = folder / "reference.wav"
    run(
        ["-i", str(source), *flags("-map 0:a:0 -vn"),
         *flags("-af aresample=48000:async=1:first_pts=0 -c:a pcm_s16le"), str(reference)]
    )  # fmt: skip

    stage("Analyzing the music")
    music = analyze_music(reference, [])
    cuts = [t for t in music.beats[::BEATS_PER_SHOT] if t <= music.duration]
    if len(cuts) > 1:
        cuts = [t for t in cuts if t - cuts[0] <= MONTAGE_SECONDS + 1]
    if len(cuts) < 2 or cuts[-1] - cuts[0] < MONTAGE_SECONDS / 2:
        length = min(MONTAGE_SECONDS, music.duration)
        cuts = [i * FALLBACK_SHOT for i in range(int(length / FALLBACK_SHOT) + 1)]
    shots = list(itertools.pairwise(cuts))
    if not shots:
        raise edit.CannotMakeVideo("The sound is too short for a video.")

    stage("Scoring the clips")
    pool = [
        SyncedClip(
            id=r["id"],
            contributor=str(r["person"]),
            handle=r["handle"],
            original=storage.path(r["storage_key"]),
            proxy=storage.path(r["preview_key"]),
            duration=r["duration_s"],
            offset=0.0,
        )
        for r in rows
    ]
    source_event = Event(
        name=event["name"],
        hashtag=event["hashtag"],
        reference_audio=reference,
        clips=pool,
    )
    analyses = analyze_clips(source_event, folder / "analysis")

    # Each clip's best stretch as long as a shot, best clips first. A stretch is only
    # as good as its worst second: a hand over the lens spoils the whole shot.
    length = max(end - start for start, end in shots)
    best = []
    for clip in pool:
        if clip.id not in analyses or not analyses[clip.id].windows:
            continue
        windows = analyses[clip.id].windows
        value, window = max(
            (
                (
                    min(
                        picture_value(other)
                        for other in windows
                        if other.end > w.start and other.start < w.start + length
                    ),
                    w,
                )
                for w in windows
                if w.start + length <= clip.duration or w is windows[0]
            ),
            key=lambda pair: pair[0],
        )
        best.append((value, clip, window))
    if not best:
        raise edit.CannotMakeVideo("None of the clips could be read.")
    best.sort(key=lambda item: -item[0])
    # The chosen ones play in the order they were filmed (the file names are times).
    names = {r["id"]: r["original_name"] for r in rows}
    chosen = sorted(best[: len(shots)], key=lambda item: names[item[1].id])

    clips, segments = [], []
    for k, (start, end) in enumerate(shots):
        value, clip, window = chosen[k % len(chosen)]
        at = max(0.0, min(window.start, clip.duration - (end - start)))
        # One entry per shot, because each places its clip differently on the music.
        shot = clip.model_copy(update={"id": f"{clip.id}#{k}", "offset": start - at})
        clips.append(shot)
        segments.append(
            Segment(
                clip_id=shot.id,
                contributor=shot.contributor,
                start=start,
                end=end,
                crop_x=window.crop_x,
                score=value,
            )
        )
    moment = Moment(
        start=shots[0][0],
        end=shots[-1][1],
        mood=MOOD,
        score=0.0,
        contributors=list(dict.fromkeys(c.contributor for c in clips)),
    )
    montage_event = source_event.model_copy(update={"clips": clips})
    plan = EditPlan(moment=moment, segments=segments, caption="")

    stage("Rendering the video")
    render(montage_event, plan, folder / "video.mp4")
    reference.unlink(missing_ok=True)

    return {
        "caption": caption(montage_event, moment, segments, clips),
        "seconds": moment.end - moment.start,
        "mood": moment.mood,
        "synced": True,
        "mode": "auto",
        "segments": [
            {
                "clip_id": s.clip_id.split("#")[0],
                "start": s.start - moment.start,
                "end": s.end - moment.start,
                "reasons": s.reasons,
            }
            for s in segments
        ],
    }


def main(hashtag: str) -> int:
    """Makes the event's pre-made video ahead of the demo."""
    root = data_dir()
    with closing(db.connect(root / "app.db")) as conn:
        event = conn.execute(
            "SELECT * FROM events WHERE hashtag = ?", (hashtag.lstrip("#"),)
        ).fetchone()
        if event is None:
            print(f"there is no event #{hashtag}", file=sys.stderr)
            return 1
        rows = edit.ready_clips(conn, event["id"])
    video, details = build(
        event,
        rows,
        LocalStorage(root / "uploads"),
        lambda text: print(text, flush=True),
    )
    print(f"{video} ({details['seconds']:.1f} s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
