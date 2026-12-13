"""Sync all the clips of one event and save the result (spec IV).

There is no soundboard recording yet, so clips are matched to each other (IV-2).
The result is a plain JSON file, so the staff screen can show it without recomputing.
"""

import json
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from app import db
from app.pipeline.media import MediaError, probe
from app.sync.audio import SAMPLE_RATE, load_audio
from app.sync.engine import Reference, SyncResult, sync_clip
from app.sync.network import NO_OVERLAP, Link, NetworkResult, sync_clips

Progress = Callable[[int, int], None]


def result_path(root: Path, event_id: int) -> Path:
    return root / "sync" / f"{event_id}.json"


def reference_file(root: Path, event_id: int) -> Path:
    """Where the soundboard recording for an event is kept (spec I-7)."""
    return root / "reference" / f"{event_id}.audio"


def _link(link: Link) -> dict:
    return {
        "a": link.a,
        "b": link.b,
        "offset": link.offset_s,
        "rate": link.rate,
        "confidence": link.confidence,
        "windows": link.windows,
        "overlap": link.overlap_s,
    }


def _started_at(members: list[dict], times: dict[str, float]) -> float | None:
    """When a group's timeline began, as a clock time, from the clips' recording times.

    Phone clocks are often wrong, so the middle value of what the clips say is used,
    not any one of them. None when no clip has a recording time.
    """
    starts = sorted(times[c["id"]] - c["offset"] for c in members if c["id"] in times)
    return starts[len(starts) // 2] if starts else None


def build_report(
    clips: list[dict], result: NetworkResult, times: dict[str, float] | None = None
) -> dict:
    """The result in the shape the staff screen reads.

    For a synced clip, `offset` is where it starts on its group's timeline and `rate`
    is timeline seconds per clip second (recorder drift). Groups are separate timelines.
    """
    by_id = {c["id"]: c for c in clips}
    groups: dict[int, list[dict]] = {}
    for placement in result.placements.values():
        if placement.group is None:
            continue
        clip = by_id[placement.id]
        groups.setdefault(placement.group, []).append(
            {
                "id": clip["id"],
                "name": clip["name"],
                "duration": clip["duration"],
                "offset": placement.offset_s,
                "rate": placement.rate,
                "confidence": placement.confidence,
            }
        )
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "groups": [
            {
                "id": g,
                "reference": result.references[g],
                "started_at": _started_at(members, times or {}),
                "duration": max(
                    c["offset"] + c["duration"] * c["rate"] for c in members
                ),
                "clips": sorted(members, key=lambda c: c["offset"]),
            }
            for g, members in sorted(groups.items())
        ],
        "unsynced": [
            {
                "id": p.id,
                "name": by_id[p.id]["name"],
                "duration": by_id[p.id]["duration"],
                "reason": p.reason,
                # Nothing to match it against, as opposed to matched badly.
                "alone": p.reason == NO_OVERLAP,
                "started_at": (times or {}).get(p.id),
            }
            for p in result.placements.values()
            if p.status == "unsynced"
        ],
        "links": [_link(link) for link in result.links],
        "conflicts": result.conflicts,
    }


def build_soundboard_report(
    clips: list[dict], results: dict[str, SyncResult], reference_s: float
) -> dict:
    """The result when every clip was matched to the soundboard recording (IV-1).

    The timeline is the recording's own, so offsets are seconds into it. `origin` is
    where the first clip starts, so the staff screen can begin playing there instead
    of at the start of a possibly hours-long recording.
    """
    placed = [
        {
            "id": c["id"],
            "name": c["name"],
            "duration": c["duration"],
            "offset": results[c["id"]].offset_s,
            "rate": 1.0 + (results[c["id"]].drift_ppm or 0.0) * 1e-6,
            "confidence": results[c["id"]].confidence,
        }
        for c in clips
        if results[c["id"]].status == "synced"
    ]
    groups = []
    if placed:
        groups.append(
            {
                "id": 0,
                "reference": None,  # the recording is not one of the clips
                "origin": min(c["offset"] for c in placed),
                "duration": max(
                    c["offset"] + c["duration"] * c["rate"] for c in placed
                ),
                "clips": sorted(placed, key=lambda c: c["offset"]),
            }
        )
    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": "soundboard",
        "reference_seconds": reference_s,
        "groups": groups,
        "unsynced": [
            {
                "id": c["id"],
                "name": c["name"],
                "duration": c["duration"],
                "reason": results[c["id"]].reason,
            }
            for c in clips
            if results[c["id"]].status != "synced"
        ],
        "links": [],
        "conflicts": [],
    }


def mark_clips(root: Path, report: dict) -> None:
    """Records the outcome on the clips: 'synced' when placed on a timeline, 'unsynced'
    when staff has to look. Clips that failed, were withdrawn or are still being
    processed keep their status."""
    placed = [c["id"] for g in report["groups"] for c in g["clips"]]
    left_out = [u["id"] for u in report["unsynced"]]
    with closing(db.connect(root / "app.db")) as conn:
        for status, ids in (("synced", placed), ("unsynced", left_out)):
            for clip_id in ids:
                conn.execute(
                    "UPDATE clips SET status = ?, updated_at = ?"
                    " WHERE id = ? AND status IN ('compressed', 'synced', 'unsynced')",
                    (status, db.now(), clip_id),
                )
        conn.commit()


def recording_times(root: Path, rows) -> dict[str, float]:
    """When each clip started recording, from the file's own metadata, where it has one."""
    times: dict[str, float] = {}
    for r in rows:
        try:
            info = probe(root / "uploads" / r["storage_key"])
            stamp = info.get("format", {}).get("tags", {}).get("creation_time")
            if stamp:
                times[r["id"]] = datetime.fromisoformat(stamp).timestamp()
        except (OSError, ValueError, MediaError):
            continue  # no original, or no readable time: this clip is never ruled out
    return times


def run_event_sync(
    root: Path,
    event_id: int,
    progress: Progress | None = None,
    only: set[str] | None = None,
) -> dict:
    """Sync every usable clip of an event and write the result file.

    `only` limits it to those clip ids. Clips left out keep their status, and the
    result file then covers just the clips that were synced."""
    with closing(db.connect(root / "app.db")) as conn:
        rows = conn.execute(
            """SELECT c.id, c.original_name, c.duration_s, c.audio_key, c.storage_key
               FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
               WHERE ct.event_id = ? AND c.audio_key IS NOT NULL
                 AND c.status NOT IN ('withdrawn', 'failed')
               ORDER BY c.created_at""",
            (event_id,),
        ).fetchall()
    if only is not None:
        rows = [r for r in rows if r["id"] in only]
    clips = [
        {"id": r["id"], "name": r["original_name"], "duration": r["duration_s"]}
        for r in rows
    ]
    audio = [(r["id"], load_audio(root / "uploads" / r["audio_key"])) for r in rows]

    recording = reference_file(root, event_id)
    if recording.is_file():
        # A soundboard recording makes every clip a simple match against it (IV-1).
        reference = Reference(load_audio(recording))
        results: dict[str, SyncResult] = {}
        for n, (clip_id, samples) in enumerate(audio, start=1):
            results[clip_id] = sync_clip(reference, samples)
            if progress:
                progress(n, len(audio))
        report = build_soundboard_report(
            clips, results, reference.samples.size / SAMPLE_RATE
        )
    else:
        times = recording_times(root, rows)
        report = build_report(
            clips,
            sync_clips(audio, progress=progress, recorded_at=times),
            times,
        )

    path = result_path(root, event_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    tmp.replace(path)  # a reader never sees half a file
    mark_clips(root, report)
    return report
