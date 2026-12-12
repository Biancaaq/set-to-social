"""Hand a synced group to the edit pipeline (spec V and VI) as an event.json.

The pipeline wants one timeline that starts at the beginning of its reference audio.
A group's own timeline starts at its earliest clip, so offsets are moved to start at
the reference: a clip that began before the reference gets a negative offset, which
the pipeline simply never uses.
"""

import json
import os
from contextlib import closing
from pathlib import Path

from app import db
from app.pipeline.models import Event, SyncedClip
from app.sync.report import reference_file, result_path


class ExportError(Exception):
    """Something staff can fix: no sync result yet, or no such group."""


def export_dir(root: Path, event_id: int, group_id: int) -> Path:
    return root / "sync" / "export" / f"{event_id}-group{group_id + 1}"


def export_event(root: Path, event_id: int, group_id: int) -> Path:
    """Write event.json for one synced group and return its path."""
    path = result_path(root, event_id)
    if not path.is_file():
        raise ExportError("Sync has not been run yet.")
    report = json.loads(path.read_text(encoding="utf-8"))
    group = next((g for g in report["groups"] if g["id"] == group_id), None)
    if group is None:
        raise ExportError("There is no such group of synced clips.")

    ids = [c["id"] for c in group["clips"]]
    with closing(db.connect(root / "app.db")) as conn:
        event = conn.execute(
            "SELECT * FROM events WHERE id = ?", (event_id,)
        ).fetchone()
        marks = ",".join("?" * len(ids))
        rows = {
            r["id"]: r
            for r in conn.execute(
                f"""SELECT c.id, c.storage_key, c.preview_key, c.audio_key, ct.id AS who,
                           ct.handle, n.nudge_ms
                    FROM clips c
                    JOIN contributors ct ON ct.id = c.contributor_id
                    LEFT JOIN clip_nudges n ON n.clip_id = c.id
                    WHERE c.id IN ({marks})""",
                ids,
            )
        }
    out = export_dir(root, event_id, group_id)
    out.mkdir(parents=True, exist_ok=True)

    def rel(target: Path) -> Path:
        return Path(os.path.relpath(target, out))

    uploads = root / "uploads"
    if group["reference"] is not None:
        # No soundboard recording: the best-sounding clip is the reference.
        ref = next(c for c in group["clips"] if c["id"] == group["reference"])
        reference_audio = uploads / rows[ref["id"]]["audio_key"]
        shift = ref["offset"]
    else:
        reference_audio, shift = reference_file(root, event_id), 0.0
        if not reference_audio.is_file():
            raise ExportError("The soundboard recording this sync used is missing.")

    clips = [
        SyncedClip(
            id=c["id"],
            contributor=str(rows[c["id"]]["who"]),
            handle=rows[c["id"]]["handle"],
            original=rel(uploads / rows[c["id"]]["storage_key"]),
            proxy=rel(uploads / rows[c["id"]]["preview_key"]),
            duration=c["duration"],
            offset=c["offset"] - shift,
            rate=c["rate"],
            nudge=(rows[c["id"]]["nudge_ms"] or 0) / 1000,
            confidence=c["confidence"],
        )
        for c in group["clips"]
        if c["id"] in rows
    ]
    event_json = Event(
        name=event["name"],
        hashtag=event["hashtag"],
        reference_audio=rel(reference_audio),
        clips=clips,
    )
    target = out / "event.json"
    target.write_text(event_json.model_dump_json(indent=2), encoding="utf-8")
    return target
