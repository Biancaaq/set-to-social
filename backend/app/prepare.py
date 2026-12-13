"""What the worker does for an event without being asked, and what it was made from.

Three steps: 'sync' lines the clips up (the sync screen), 'drafts' finds the videos
staff can choose from, and 'replay' names the songs of the concert replay. Each remembers its inputs, so it runs again only when they change,
and one that failed isn't repeated on the same inputs. The API reads the same to say what
is waiting.
"""

import json
import sqlite3
import time
from pathlib import Path

from app import edit
from app.replay.model import hidden_clips
from app.sync.report import reference_file

# The replay is last: naming songs asks an outside service, so it is the slowest.
STEPS = ("sync", "drafts", "replay")
# Fewer cameras than this cannot make a video.
MIN_CAMERAS = 2
# An upload that received nothing for this long was given up, so nobody waits for it.
UPLOAD_IDLE_S = 120


def inputs(
    conn: sqlite3.Connection, root: Path, event_id: int, *, local: bool = False
) -> dict[str, str]:
    """The steps that apply to the event now, each with what it would be made from."""
    rows = edit.ready_clips(conn, event_id)
    try:
        stat = reference_file(root, event_id).stat()
        recording = [stat.st_size, stat.st_mtime_ns]
    except OSError:
        recording = None
    clips = sorted((r["id"], r["nudge_ms"]) for r in rows)
    # Nudges don't move the sync result, only the videos.
    synced = [[clip for clip, _ in clips], recording]
    out = {}
    if sum(r["audio_key"] is not None for r in rows) >= MIN_CAMERAS:
        out["sync"] = json.dumps(synced)
    if len({edit.camera(r, local=local) for r in rows}) >= MIN_CAMERAS:
        out["drafts"] = json.dumps([synced, [nudge for _, nudge in clips]])
    if "sync" in out:
        # Clips staff keep out of the replay change its lineup, not the sync.
        out["replay"] = json.dumps([synced, sorted(hidden_clips(conn, event_id))])
    return out


def arriving(conn: sqlite3.Connection, root: Path, event_id: int) -> bool:
    """Whether more clips of the event are about to be ready."""
    rows = conn.execute(
        """
        SELECT clips.status, clips.storage_key
        FROM clips JOIN contributors ON contributors.id = clips.contributor_id
        WHERE contributors.event_id = ?
          AND clips.status IN ('uploading', 'uploaded', 'compressing')
        """,
        (event_id,),
    ).fetchall()
    for row in rows:
        if row["status"] != "uploading":
            return True
        try:
            written = (root / "uploads" / row["storage_key"]).stat().st_mtime
        except OSError:
            continue
        if time.time() - written < UPLOAD_IDLE_S:
            return True
    return False


def states(
    conn: sqlite3.Connection,
    root: Path,
    event_id: int,
    *,
    worker_running: bool,
    local: bool = False,
) -> dict[str, dict]:
    """Where each step is: idle (nothing to do), waiting, running, done or failed."""
    wanted = inputs(conn, root, event_id, local=local)
    rows = {
        r["step"]: r
        for r in conn.execute(
            "SELECT * FROM preparations WHERE event_id = ?", (event_id,)
        )
    }
    out = {}
    for step in STEPS:
        row = rows.get(step)
        if row is not None and row["status"] == "running" and worker_running:
            state = "running"
        elif step not in wanted:
            state = "idle"
        elif row is None or row["inputs"] != wanted[step] or row["status"] == "running":
            state = "waiting"
        else:
            state = row["status"]
        current = row if state in ("running", "done", "failed") else None
        out[step] = {
            "state": state,
            "done": current["done"] if current else 0,
            "total": current["total"] if current else 0,
            "stage": current["stage"] if current else None,
            "error": current["error"] if current else None,
        }
    return out
