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
from app.sync.audio import load_audio
from app.sync.network import Link, NetworkResult, sync_clips

Progress = Callable[[int, int], None]


def result_path(root: Path, event_id: int) -> Path:
    return root / "sync" / f"{event_id}.json"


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


def build_report(clips: list[dict], result: NetworkResult) -> dict:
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
            }
            for p in result.placements.values()
            if p.status == "unsynced"
        ],
        "links": [_link(link) for link in result.links],
        "conflicts": result.conflicts,
    }


def run_event_sync(root: Path, event_id: int, progress: Progress | None = None) -> dict:
    """Sync every usable clip of an event and write the result file."""
    with closing(db.connect(root / "app.db")) as conn:
        rows = conn.execute(
            """SELECT c.id, c.original_name, c.duration_s, c.audio_key
               FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
               WHERE ct.event_id = ? AND c.audio_key IS NOT NULL
                 AND c.status NOT IN ('withdrawn', 'failed')
               ORDER BY c.created_at""",
            (event_id,),
        ).fetchall()
    clips = [
        {"id": r["id"], "name": r["original_name"], "duration": r["duration_s"]}
        for r in rows
    ]
    audio = [(r["id"], load_audio(root / "uploads" / r["audio_key"])) for r in rows]
    report = build_report(clips, sync_clips(audio, progress=progress))

    path = result_path(root, event_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    tmp.replace(path)  # a reader never sees half a file
    return report
