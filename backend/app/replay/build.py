"""Make the lineup for an event from its saved sync result."""

import json
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from app import db
from app.replay.groups import replay_groups
from app.replay.model import hidden_clips
from app.replay.recognize import Recognizer
from app.replay.segments import Found, SourceAt, find_songs
from app.sync.report import reference_file, result_path

Progress = Callable[[int, int], None]


class NothingToBuild(RuntimeError):
    """Sync has not been run, or it placed no clips."""


def _clip_source(group: dict, audio: dict[str, Path]) -> SourceAt:
    """Reads a group's sound from whichever clip covers the moment, the surest first."""

    def source_at(t: float) -> tuple[Path, float] | None:
        covering = [
            c
            for c in group["clips"]
            if c["id"] in audio
            and c["offset"] <= t <= c["offset"] + c["duration"] * c["rate"]
        ]
        if not covering:
            return None
        best = max(covering, key=lambda c: c["confidence"])
        return audio[best["id"]], (t - best["offset"]) / best["rate"]

    return source_at


def _recording_source(recording: Path) -> SourceAt:
    """With a soundboard recording, the timeline *is* the recording's own clock."""
    return lambda t: (recording, t)


def build_replay(
    root: Path,
    event_id: int,
    recognizer: Recognizer | None,
    progress: Progress | None = None,
) -> int:
    """Name the songs of every group and save them. Returns how many songs were found.

    Footage that already has a lineup is not asked about again: a group whose clips are
    the same as last time keeps its songs, wherever sync numbered it this time. That
    covers what staff typed in, which is never replaced, and what the recognition
    service named, which costs a request to find out.
    """
    path = result_path(root, event_id)
    if not path.is_file():
        raise NothingToBuild("Run sync first: the replay is built from its result.")
    report = json.loads(path.read_text(encoding="utf-8"))

    with closing(db.connect(root / "app.db")) as conn:
        groups = [
            g for g in replay_groups(report, hidden_clips(conn, event_id)) if g["clips"]
        ]
        if not groups:
            raise NothingToBuild("Sync placed no clips, so there is nothing to replay.")
        audio = {
            r["id"]: root / "uploads" / r["audio_key"]
            for r in conn.execute(
                "SELECT c.id, c.audio_key FROM clips c"
                " JOIN contributors ct ON ct.id = c.contributor_id"
                " WHERE ct.event_id = ? AND c.audio_key IS NOT NULL",
                (event_id,),
            )
        }
        # Songs saved before groups had keys belong to the group they were made for.
        by_id = {g["id"]: g["key"] for g in groups}
        for row in conn.execute(
            "SELECT id, group_id FROM segments WHERE event_id = ? AND group_key IS NULL",
            (event_id,),
        ).fetchall():
            if row["group_id"] in by_id:
                conn.execute(
                    "UPDATE segments SET group_key = ? WHERE id = ?",
                    (by_id[row["group_id"]], row["id"]),
                )
        conn.commit()
        sources: dict[str, set[str]] = {}
        for row in conn.execute(
            "SELECT group_key, source FROM segments WHERE event_id = ?"
            " AND group_key IS NOT NULL",
            (event_id,),
        ):
            sources.setdefault(row["group_key"], set()).add(row["source"])

    recording = reference_file(root, event_id)
    use_recording = report.get("mode") == "soundboard" and recording.is_file()

    reused: dict[str, int] = {}  # group key -> the number sync gave it this time
    found: list[tuple[dict, Found]] = []
    for n, group in enumerate(groups, start=1):
        have = sources.get(group["key"], set())
        if "staff" in have or "recognized" in have:
            reused[group["key"]] = group["id"]
        else:
            span = (min(c["offset"] for c in group["clips"]), group["duration"])
            source = (
                _recording_source(recording)
                if use_recording
                else _clip_source(group, audio)
            )
            found += [(group, s) for s in find_songs(span, source, recognizer)]
        if progress:
            progress(n, len(groups))

    with closing(db.connect(root / "app.db")) as conn:
        # Replaced as one step, so a reader never sees half a lineup.
        for key, number in reused.items():
            conn.execute(
                "UPDATE segments SET group_id = ? WHERE event_id = ? AND group_key = ?",
                (number, event_id, key),
            )
        keep = ",".join("?" for _ in reused)
        conn.execute(
            "DELETE FROM segments WHERE event_id = ? AND source != 'staff'"
            f" AND (group_key IS NULL OR group_key NOT IN ({keep}))",
            (event_id, *reused),
        )
        conn.executemany(
            "INSERT INTO segments (event_id, group_id, start_s, end_s, artist, title,"
            " source, created_at, group_key) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    event_id,
                    g["id"],
                    s.start,
                    s.end,
                    s.artist,
                    s.title,
                    s.source,
                    db.now(),
                    g["key"],
                )
                for g, s in found
            ],
        )
        conn.commit()
    return sum(1 for _, s in found if s.source == "recognized")
