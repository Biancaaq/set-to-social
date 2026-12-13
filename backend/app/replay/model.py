"""What the replay screens read: the lineup in order, and the cameras for each stretch."""

import json
import sqlite3
from pathlib import Path

from app.replay.groups import replay_groups
from app.sync.report import result_path

DEAD = ("withdrawn", "failed")


def _report(root: Path, event_id: int) -> dict:
    path = result_path(root, event_id)
    if not path.is_file():
        return {"groups": []}
    return json.loads(path.read_text(encoding="utf-8"))


def _nudges(conn: sqlite3.Connection) -> dict[str, float]:
    return {
        r["clip_id"]: r["nudge_ms"] / 1000
        for r in conn.execute("SELECT clip_id, nudge_ms FROM clip_nudges")
    }


def hidden_clips(conn: sqlite3.Connection, event_id: int) -> set[str]:
    """Clips staff keeps out of the replay."""
    return {
        r["id"]
        for r in conn.execute(
            """SELECT c.id FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
               WHERE ct.event_id = ? AND c.replay_hidden = 1""",
            (event_id,),
        )
    }


def live_clips(conn: sqlite3.Connection, event_id: int) -> dict[str, dict]:
    """Clips that can be watched now: they have a playable copy, weren't withdrawn and
    aren't hidden from the replay."""
    rows = conn.execute(
        """SELECT c.id, ct.handle FROM clips c
           JOIN contributors ct ON ct.id = c.contributor_id
           WHERE ct.event_id = ? AND c.preview_key IS NOT NULL
             AND c.status NOT IN ('withdrawn', 'failed')
             AND c.replay_hidden = 0""",
        (event_id,),
    )
    return {r["id"]: {"handle": r["handle"]} for r in rows}


def _order(groups: list[dict]) -> list[dict]:
    """Chronological where the clips' recording times say so, else the order they came."""
    return sorted(
        groups,
        key=lambda g: (g.get("started_at") is None, g.get("started_at") or 0, g["id"]),
    )


def load_concert(conn: sqlite3.Connection, root: Path, event: sqlite3.Row) -> dict:
    """The concert as a viewer sees it. Only footage that can still be shown is in it."""
    report = _report(root, event["id"])
    live = live_clips(conn, event["id"])
    nudge = _nudges(conn)

    groups = []
    for g in _order(replay_groups(report, hidden_clips(conn, event["id"]))):
        clips = [c for c in g["clips"] if c["id"] in live]
        if not clips:
            continue
        clips.sort(key=lambda c: c["offset"])
        groups.append(
            {
                "id": g["id"],
                "started_at": g.get("started_at"),
                "duration": g["duration"],
                "clips": [
                    {
                        "id": c["id"],
                        "camera": n,
                        "credit": live[c["id"]]["handle"],
                        "duration": c["duration"],
                        "offset": c["offset"],
                        "rate": c["rate"],
                        "nudge": nudge.get(c["id"], 0.0),
                        "confidence": c["confidence"],
                    }
                    for n, c in enumerate(clips, start=1)
                ],
            }
        )

    rank = {g["id"]: n for n, g in enumerate(groups)}
    rows = conn.execute(
        "SELECT * FROM segments WHERE event_id = ? AND end_s > start_s", (event["id"],)
    ).fetchall()
    rows = sorted(
        (r for r in rows if r["group_id"] in rank),
        key=lambda r: (rank[r["group_id"]], r["start_s"]),
    )
    segments = [
        {
            "id": r["id"],
            "group": r["group_id"],
            "start": r["start_s"],
            "end": r["end_s"],
            "artist": r["artist"],
            "title": r["title"],
        }
        for r in rows
    ]

    # The dashboard under the video: artists in the order they first play, each with
    # their songs in the order they play.
    artists: dict[str, dict] = {}
    for s in segments:
        name = (s["artist"] or "").strip() or None
        entry = artists.setdefault((name or "").casefold(), {"name": name, "songs": []})
        entry["songs"].append(s["id"])
    return {
        "event": {"name": event["name"], "hashtag": event["hashtag"]},
        "groups": groups,
        "segments": segments,
        "artists": list(artists.values()),
    }
