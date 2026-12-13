"""The stretches of footage the replay is made of."""

import hashlib
from collections.abc import Collection


def group_key(group: dict) -> str:
    """Names a group by the clips in it. Sync numbers its groups from 0 each time, so
    the number says nothing about which footage a lineup was made for; this does."""
    ids = ",".join(sorted(c["id"] for c in group["clips"]))
    return hashlib.sha1(ids.encode()).hexdigest()[:16]


def replay_groups(report: dict, hidden: Collection[str] = ()) -> list[dict]:
    """The sync result's groups, plus a group of one for each clip nothing else matched.

    A song filmed by a single phone has no second camera to line up with, but it still
    belongs in the concert. Such a clip has its own clock, starting at 0, so nothing is
    claimed about where it sits relative to other footage. A clip sync turned down for
    any other reason stays out: it might be misplaced.

    Clips in `hidden` (kept out of the replay by staff) are left out, and a group with
    none left is dropped. Every group carries its `key`.
    """
    solo = [
        {
            "id": _solo_id(u["id"]),
            "reference": u["id"],
            "started_at": u.get("started_at"),
            "origin": 0.0,
            "duration": u["duration"],
            "clips": [
                {
                    "id": u["id"],
                    "name": u["name"],
                    "duration": u["duration"],
                    "offset": 0.0,
                    "rate": 1.0,
                    "confidence": 1.0,
                }
            ],
        }
        for u in report.get("unsynced", [])
        if u.get("alone") and u.get("duration")
    ]
    groups = [*report["groups"], *sorted(solo, key=lambda g: g["id"])]
    shown = []
    for g in groups:
        clips = [c for c in g["clips"] if c["id"] not in hidden]
        if clips:
            g = {**g, "clips": clips}
            shown.append({**g, "key": group_key(g)})
    return shown


def _solo_id(clip_id: str) -> int:
    """Stable for a clip, so a lineup staff corrected still points at the right footage
    after sync runs again. Far above the numbers sync gives its own groups."""
    return 1_000_000 + int(clip_id[:7], 16)
