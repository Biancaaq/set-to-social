"""Turns an event's uploaded clips into videos, using app.pipeline.

The HD originals are rendered, the compressed copies made after upload are scored.
"""

import json
import logging
import sqlite3
from collections.abc import Callable
from pathlib import Path

from app.pipeline import sync
from app.pipeline.media import flags, run, video_info
from app.pipeline.models import (
    Candidate,
    EditPlan,
    Event,
    Moment,
    Style,
    SyncedClip,
    Transition,
)
from app.pipeline.moments import find_moments
from app.pipeline.music import analyze_music
from app.pipeline.planner import build_plan, caption, segments_from_picks
from app.pipeline.render import render
from app.pipeline.run import analyze_clips
from app.settings import data_dir
from app.storage import LocalStorage
from app.sync.report import reference_file

log = logging.getLogger(__name__)

# How many drafts are prepared for staff, each from a different moment.
DRAFTS = 3

# What `reference_clip` holds when the music is the soundboard recording, not a clip.
SOUNDBOARD = "soundboard"


class CannotMakeVideo(RuntimeError):
    """The clips aren't enough for a video. The message is shown to staff as is."""


def ready_clips(conn: sqlite3.Connection, event_id: int) -> list[sqlite3.Row]:
    """Clips that have their compressed copy, oldest first."""
    return conn.execute(
        """
        SELECT clips.*, contributors.handle, contributors.id AS person,
               COALESCE(clip_nudges.nudge_ms, 0) AS nudge_ms
        FROM clips JOIN contributors ON contributors.id = clips.contributor_id
        LEFT JOIN clip_nudges ON clip_nudges.clip_id = clips.id
        WHERE contributors.event_id = ?
          AND clips.status IN ('compressed', 'synced', 'unsynced')
        ORDER BY clips.created_at, clips.id
        """,
        (event_id,),
    ).fetchall()


def camera(row: sqlite3.Row, *, local: bool = False) -> str:
    """What counts as a separate camera: the person, once sync can say when each clip
    was filmed. Until then every clip, so one person's uploads are enough to try it.
    The local development app does the same, for one person trying the whole pipeline."""
    if local or not sync.AVAILABLE:
        return row["id"]
    return str(row["person"])


class SelectionError(ValueError):
    """The chosen segments can't make a video. The message is shown to staff as is."""


KEEP, REJECT = "keep", "reject"


def candidate(row: sqlite3.Row) -> Candidate:
    return Candidate(
        slot=row["slot"],
        clip_id=row["clip_id"],
        contributor=row["contributor"],
        start=row["start_s"],
        end=row["end_s"],
        crop_x=row["crop_x"],
        transition=Transition.model_validate_json(row["transition"]),
        is_drop=bool(row["is_drop"]),
        score=row["score"],
        reasons=json.loads(row["reasons"]),
        suggested=bool(row["suggested"]),
    )


def conflicts(rows: list[sqlite3.Row]) -> list[str]:
    """Slots (1-based, as staff see them) with more than one segment kept."""
    kept: dict[int, int] = {}
    for r in rows:
        if r["decision"] == KEEP:
            kept[r["slot"]] = kept.get(r["slot"], 0) + 1
    return [str(slot + 1) for slot, n in sorted(kept.items()) if n > 1]


def resolve(rows: list[sqlite3.Row]) -> tuple[list[sqlite3.Row], list[int]]:
    """One candidate per slot from staff's decisions, and the slots (0-based) that got
    theirs automatically.

    A slot needs exactly one segment, so: one kept -> that one; none kept -> the best that
    wasn't rejected (the automatic pick if it's still allowed); more than one kept, or every
    segment of a slot rejected -> SelectionError, because the video can't have two cameras
    at once, nor a hole.
    """
    by_slot: dict[int, list[sqlite3.Row]] = {}
    for r in rows:
        by_slot.setdefault(r["slot"], []).append(r)
    if not by_slot:
        raise SelectionError("There are no segments to choose from.")
    if bad := conflicts(rows):
        raise SelectionError(
            f"Keep only one segment for each slot. Slot {', '.join(bad)} has more."
        )
    chosen, automatic, empty = [], [], []
    for slot in sorted(by_slot):
        options = by_slot[slot]
        kept = [r for r in options if r["decision"] == KEEP]
        if kept:
            chosen.append(kept[0])
            continue
        allowed = [r for r in options if r["decision"] != REJECT]
        if not allowed:
            empty.append(str(slot + 1))
            continue
        chosen.append(max(allowed, key=lambda r: (r["suggested"], r["score"])))
        automatic.append(slot)
    if empty:
        raise SelectionError(
            f"Every segment of slot {', '.join(empty)} was rejected. "
            "Keep one, or take a rejection back."
        )
    return chosen, automatic


def _prepare(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
    reference_id: str | None = None,
    *,
    local: bool = False,
) -> tuple[Event, str, Path]:
    """The pipeline's input for the clips, and the file with the music.

    The music is the soundboard recording when staff uploaded one (spec I-7), otherwise
    the sound of one clip: the longest, or `reference_id` when the segments were planned
    earlier, because their times are measured on that clock. Returns what the music is:
    SOUNDBOARD or a clip id.
    """
    folder.mkdir(parents=True, exist_ok=True)

    stage("Preparing the sound")
    originals = [storage.path(r["storage_key"]) for r in rows]
    infos = [video_info(path) for path in originals]
    soundboard = reference_file(data_dir(), event["id"])
    if reference_id == SOUNDBOARD and not soundboard.is_file():
        raise CannotMakeVideo(
            "The soundboard recording isn't available any more. Discard this video "
            "and use a newer draft."
        )
    if reference_id in (None, SOUNDBOARD) and soundboard.is_file():
        source, music_id = soundboard, SOUNDBOARD
    else:
        with_sound = [i for i, info in enumerate(infos) if info.has_audio]
        if not with_sound:
            raise CannotMakeVideo("None of the clips has sound.")
        if reference_id is None:
            longest = max(with_sound, key=lambda i: infos[i].duration)
        else:
            longest = next(
                (i for i in with_sound if rows[i]["id"] == reference_id), None
            )
            if longest is None:
                raise CannotMakeVideo(
                    "The clip whose sound was the music isn't available any more. "
                    "Discard this video and use a newer draft."
                )
        source, music_id = originals[longest], rows[longest]["id"]
    reference = folder / "reference.wav"
    run(
        ["-i", str(source), *flags("-map 0:a:0 -vn"),
         *flags("-af aresample=48000:async=1:first_pts=0 -c:a pcm_s16le"), str(reference)]
    )  # fmt: skip

    placements = sync.sync_clips(reference, originals)
    clips = [
        SyncedClip(
            id=row["id"],
            contributor=camera(row, local=local),
            handle=row["handle"],
            original=original,
            proxy=storage.path(row["preview_key"]),
            duration=info.duration,
            offset=place.offset,
            rate=place.rate,
            nudge=row["nudge_ms"] / 1000,  # staff's correction (spec IV-5)
            confidence=place.confidence,
        )
        for row, original, info, place in zip(
            rows, originals, infos, placements, strict=True
        )
    ]
    pipeline_event = Event(
        name=event["name"],
        hashtag=event["hashtag"],
        reference_audio=reference,
        clips=clips,
    )
    return pipeline_event, music_id, reference


def _plans(
    pipeline_event: Event, folder: Path, stage: Callable[[str], None]
) -> list[EditPlan]:
    """Music, scores and moments, then an edit plan with its candidates for each."""
    stage("Analyzing the music")
    music = analyze_music(pipeline_event.reference_audio, [])

    stage("Scoring the clips")
    # Scores are kept per event, so the next drafts only score the new clips.
    analyses = analyze_clips(pipeline_event, folder.parent / "analysis")
    pipeline_event.clips = [c for c in pipeline_event.clips if c.id in analyses]

    stage("Choosing the moments and the angles")
    plans = []
    for moment in find_moments(pipeline_event, music, analyses, DRAFTS):
        try:
            plans.append(build_plan(pipeline_event, music, analyses, moment))
        except ValueError:  # the other moments are still worth having
            log.warning("No plan for the moment at %.1f s", moment.start, exc_info=True)
    if not plans:
        raise CannotMakeVideo(
            "No moment to cut yet. It takes at least two people with clear footage "
            "covering the same 15 seconds or more."
        )
    return plans


def _render(
    pipeline_event: Event,
    plan: EditPlan,
    rows: list[sqlite3.Row],
    folder: Path,
    stage: Callable[[str], None],
) -> dict:
    """Credits, renders folder/video.mp4 and returns what is in it."""
    # The caption credits people, not cameras.
    people = {r["id"]: str(r["person"]) for r in rows}
    credited = [
        s.model_copy(update={"contributor": people[s.clip_id]}) for s in plan.segments
    ]
    text = caption(pipeline_event, plan.moment, credited, pipeline_event.clips)

    stage("Rendering the video")
    render(pipeline_event, plan, folder / "video.mp4")
    pipeline_event.reference_audio.unlink(missing_ok=True)

    return {
        "caption": text,
        "seconds": plan.moment.end - plan.moment.start,
        "mood": plan.moment.mood,
        "template": plan.style.template,
        "synced": sync.AVAILABLE,
        "segments": [
            {
                "clip_id": s.clip_id,
                "start": s.start - plan.moment.start,
                "end": s.end - plan.moment.start,
                "reasons": s.reasons,
            }
            for s in plan.segments
        ],
    }


def plan_drafts(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
    *,
    local: bool = False,
) -> list[dict]:
    """Finds up to DRAFTS moments and the cameras for each of their slots, without
    rendering.

    Returns one plan for the database per moment: `moment`, `reference_clip` and
    `slots`, and the `candidates` to choose from, with their position in their clip for
    previews.
    """
    pipeline_event, reference_clip, reference = _prepare(
        event, rows, storage, folder, stage, local=local
    )
    try:
        plans = _plans(pipeline_event, folder, stage)
    finally:
        reference.unlink(missing_ok=True)
    by_id = {c.id: c for c in pipeline_event.clips}
    return [
        {
            "reference_clip": reference_clip,
            "moment": plan.moment.model_dump(mode="json"),
            "slots": 1 + max(c.slot for c in plan.candidates),
            "beats": plan.beats,
            "drops": plan.drops,
            "candidates": [
                {
                    **c.model_dump(mode="json"),
                    "clip_start": max(by_id[c.clip_id].to_clip(c.start), 0.0),
                    "clip_end": by_id[c.clip_id].to_clip(c.end),
                }
                for c in plan.candidates
            ],
        }
        for plan in plans
    ]


def render_chosen(
    event: sqlite3.Row,
    rows: list[sqlite3.Row],
    storage: LocalStorage,
    folder: Path,
    stage: Callable[[str], None],
    plan: dict,
    picks: list[Candidate],
    *,
    local: bool = False,
) -> dict:
    """Renders the video made of one chosen candidate per slot of `plan` (as
    plan_drafts returned it). Writes folder/video.mp4 and returns what is in it."""
    available = {r["id"] for r in rows}
    if missing := {p.clip_id for p in picks} - available:
        raise CannotMakeVideo(
            f"A chosen clip ({', '.join(sorted(missing))}) isn't available any more."
        )
    pipeline_event, _, _ = _prepare(
        event, rows, storage, folder, stage, plan["reference_clip"], local=local
    )
    moment = Moment.model_validate(plan["moment"])
    segments = segments_from_picks(picks)
    edit_plan = EditPlan(
        moment=moment,
        segments=segments,
        caption="",
        # Drafts made before there were templates have none of these.
        beats=plan.get("beats", []),
        drops=plan.get("drops", []),
        style=Style.model_validate(plan.get("style", {})),
    )
    return _render(pipeline_event, edit_plan, rows, folder, stage)
