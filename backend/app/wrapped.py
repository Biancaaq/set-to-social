"""Festival Wrapped statistics and account-scoped API."""

import json
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from datetime import time as wall_time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.db import get_db
from app.staff_auth import Identity, require_internal_staff
from app.sync.report import reference_file, result_path
from app.upload_auth import require_upload_email

router = APIRouter(prefix="/api")
Db = Annotated[sqlite3.Connection, Depends(get_db)]
ELIGIBLE = """
    SELECT c.id, c.duration_s, c.status AS clip_status, c.audio_key, c.uploaded_at, ct.firebase_uid,
           w.status, w.matches, w.completed_at
    FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
    LEFT JOIN wrapped_clips w ON w.clip_id = c.id
    WHERE ct.event_id = ? AND c.wrapped_consent = 1 AND ct.firebase_uid IS NOT NULL
      AND c.uploaded_at IS NOT NULL AND c.status NOT IN ('failed', 'withdrawn')
"""


def duration(intervals):
    total = 0.0
    end = float("-inf")
    for start, stop in sorted(intervals):
        total += max(0, stop - max(start, end))
        end = max(end, stop)
    return total


def clip_placements(root, event_id):
    report = result_path(root, event_id)
    reference = reference_file(root, event_id)
    try:
        ref_stamp = reference.stat().st_mtime_ns if reference.is_file() else None
        report_stamp = report.stat().st_mtime_ns
        data = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    soundboard = data.get("mode") == "soundboard"
    if soundboard and (ref_stamp is None or report_stamp < ref_stamp):
        return {}
    return {
        clip["id"]: (
            f"reference:{ref_stamp}" if soundboard else f"group:{group['id']}",
            clip["offset"],
            clip["rate"],
        )
        for group in data["groups"]
        for clip in group["clips"]
    }


def rankings(rows, field, festival=False, placements=None):
    intervals = defaultdict(lambda: defaultdict(list))
    contributors = defaultdict(set)
    labels = {}
    for row in rows:
        for match in json.loads(row["matches"] or "[]"):
            for name in match[field]:
                key = name.casefold()
                labels.setdefault(key, name)
                contributors[key].add(row["firebase_uid"])
                clock, offset, rate = (placements or {}).get(
                    row["id"], (row["id"], 0, 1)
                )
                intervals[key][clock].append(
                    (offset + match["start"] * rate, offset + match["end"] * rate)
                )
    values = {
        key: len(contributors[key])
        if festival
        else round(sum(duration(parts) for parts in intervals[key].values()), 1)
        for key in labels
    }
    return [
        {"name": labels[key], "value": values[key]}
        for key in sorted(values, key=lambda key: (-values[key], key))[:5]
        if values[key] > 0
    ]


def track_rankings(rows, placements):
    labels = {}
    intervals = defaultdict(lambda: defaultdict(list))
    for row in rows:
        for match in json.loads(row["matches"] or "[]"):
            title = match.get("title", "").strip()
            artist = next(iter(match.get("artists", [])), "").strip()
            if not title or not artist:
                continue
            key = (artist.casefold(), title.casefold())
            labels.setdefault(key, {"artist": artist, "name": title})
            clock, offset, rate = placements.get(row["id"], (row["id"], 0, 1))
            intervals[key][clock].append(
                (offset + match["start"] * rate, offset + match["end"] * rate)
            )
    ranks = [
        {**labels[key], "value": round(sum(duration(v) for v in clocks.values()), 1)}
        for key, clocks in intervals.items()
    ]
    return sorted(
        (rank for rank in ranks if rank["value"] > 0),
        key=lambda rank: (-rank["value"], rank["artist"].casefold(), rank["name"].casefold()),
    )[:5]


def favorite_counts(rows):
    by_person = defaultdict(list)
    for row in rows:
        by_person[row["firebase_uid"]].append(row)
    winners = [ranking[0]["name"].casefold() for clips in by_person.values()
               if (ranking := rankings(clips, "artists"))]
    return Counter(winners)


def shared_favorite(snapshot, rows, personal):
    if not snapshot or not personal or "_favorite_counts" not in snapshot:
        return None
    original = rankings(
        [row for row in rows if row["uploaded_at"] < snapshot["cutoff"]
         and row["completed_at"] is not None
         and row["completed_at"] <= snapshot["_favorite_recognition_deadline"]],
        "artists",
    )
    key = personal[0]["name"].casefold()
    if not original or original[0]["name"].casefold() != key:
        return None
    others = snapshot["_favorite_counts"].get(key, 0) - 1
    if others < 5:
        return None
    return {
        "artist": personal[0]["name"],
        "others": others,
        "matched_contributors": snapshot["artists_contributors"],
    }

def pending(row):
    return row["status"] is None and (
        row["clip_status"] in ("uploaded", "compressing")
        or row["audio_key"] is not None
    )


def publish(conn, now, grace, minimum_contributors, minimum_coverage):
    for event in conn.execute(
        "SELECT * FROM wrapped_events WHERE cutoff <= ? AND snapshot IS NULL", (now,)
    ).fetchall():
        # Read eligibility and freeze the results in one transaction.
        with conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                ELIGIBLE + " AND c.uploaded_at < ?",
                (event["event_id"], event["cutoff"]),
            ).fetchall()
            if now < event["cutoff"] + grace and any(map(pending, rows)):
                continue
            all_contributors = {row["firebase_uid"] for row in rows}
            rows = [
                row
                for row in rows
                if row["completed_at"] is not None
                and row["completed_at"] <= event["cutoff"] + grace
            ]
            snapshot = {
                "contributors": len(all_contributors),
                "cutoff": event["cutoff"],
            }
            for field in ("artists", "genres"):
                covered = {
                    row["firebase_uid"]
                    for row in rows
                    if any(m[field] for m in json.loads(row["matches"] or "[]"))
                }
                snapshot[field + "_contributors"] = len(covered)
                sufficient = (
                    len(covered) >= minimum_contributors
                    and len(covered) >= len(all_contributors) * minimum_coverage
                )
                snapshot[field] = (
                    rankings(rows, field, festival=True) if sufficient else []
                )
            counts = {name: n for name, n in favorite_counts(rows).items()
                      if n >= max(6, minimum_contributors)}
            if counts and snapshot["artists"]:
                snapshot["_favorite_counts"] = counts
                snapshot["_favorite_recognition_deadline"] = event["cutoff"] + grace
            conn.execute(
                "UPDATE wrapped_events SET snapshot = ? WHERE event_id = ? AND cutoff = ? AND snapshot IS NULL",
                (json.dumps(snapshot), event["event_id"], event["cutoff"]),
            )


class Schedule(BaseModel):
    ends_at: datetime
    timezone: str
    cutoff: datetime | None = None


class GenerateNow(BaseModel):
    action: Literal["generate_now"]


def generate_now(hashtag: str, conn: Db, request: Request):
    if not request.app.state.wrapped_recognition:
        raise HTTPException(503, "Configure ACRCloud before generating highlights.")
    # Upload timestamps are stored in whole seconds and publication uses an
    # exclusive cutoff. Include uploads that finished in the current second.
    cutoff = int(time.time()) + 1
    with conn:
        conn.execute(
            """
            INSERT INTO wrapped_events (event_id, cutoff)
            SELECT id, ? FROM events WHERE hashtag = ?
            ON CONFLICT(event_id) DO UPDATE SET cutoff = MIN(cutoff, excluded.cutoff)
            WHERE wrapped_events.snapshot IS NULL
            """,
            (cutoff, hashtag),
        )
    return schedule_status(hashtag, conn, request)


@router.get(
    "/admin/events/{hashtag}/wrapped", dependencies=[Depends(require_internal_staff)]
)
def schedule_status(hashtag: str, conn: Db, request: Request):
    row = conn.execute(
        """SELECT w.cutoff, w.snapshot FROM events e
        LEFT JOIN wrapped_events w ON w.event_id = e.id WHERE e.hashtag = ?""",
        (hashtag,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Event not found.")
    return {
        "cutoff": row["cutoff"],
        "published": row["snapshot"] is not None,
        "generating": row["snapshot"] is None
        and row["cutoff"] is not None
        and row["cutoff"] <= int(time.time()) + 1,
        "recognition_enabled": request.app.state.wrapped_recognition,
    }


@router.put(
    "/admin/events/{hashtag}/wrapped", dependencies=[Depends(require_internal_staff)]
)
def schedule(hashtag: str, body: Schedule, conn: Db):
    try:
        zone = ZoneInfo(body.timezone)
    except (ZoneInfoNotFoundError, ValueError):
        raise HTTPException(422, "Use a valid IANA event time zone.") from None
    ends_at = local_time(body.ends_at, zone)
    next_day = ends_at.date() + timedelta(days=1)
    cutoff = (
        local_time(body.cutoff, zone)
        if body.cutoff
        else datetime.combine(next_day, wall_time(12), zone)
    )
    if cutoff.timestamp() <= max(ends_at.timestamp(), time.time()):
        raise HTTPException(
            422, "The cutoff must be in the future and after the event."
        )
    with conn:
        changed = conn.execute(
            """
            INSERT INTO wrapped_events (event_id, cutoff)
            SELECT id, ? FROM events WHERE hashtag = ?
            ON CONFLICT(event_id) DO UPDATE SET cutoff = excluded.cutoff
            WHERE wrapped_events.snapshot IS NULL
            """,
            (int(cutoff.timestamp()), hashtag),
        ).rowcount
    if not changed:
        if not conn.execute(
            "SELECT 1 FROM events WHERE hashtag = ?", (hashtag,)
        ).fetchone():
            raise HTTPException(404, "Event not found.")
        raise HTTPException(409, "The festival highlights have already been published.")
    return {"cutoff": cutoff.isoformat()}


def local_time(value, zone):
    if value.tzinfo is not None:
        return value.astimezone(zone)
    aware = value.replace(tzinfo=zone)
    if aware.utcoffset() != aware.replace(fold=1).utcoffset():
        raise HTTPException(
            422,
            "Use a time outside the daylight saving transition or include an offset.",
        )
    return aware


@router.get("/events/{hashtag}/wrapped")
def recap(
    hashtag: str,
    conn: Db,
    request: Request,
    response: Response,
    identity: Annotated[Identity | None, Depends(require_upload_email)],
):
    if identity is None or identity.expires <= time.time():
        raise HTTPException(401, "Sign in to see your Wrapped.")
    event = conn.execute(
        """
        SELECT e.id, e.name, w.cutoff, w.snapshot FROM events e
        LEFT JOIN wrapped_events w ON w.event_id = e.id
        WHERE e.hashtag = ?
        """,
        (hashtag,),
    ).fetchone()
    if event is None:
        raise HTTPException(404, "Event not found.")
    rows = conn.execute(
        ELIGIBLE + " AND ct.firebase_uid = ?", (event["id"], identity.uid)
    ).fetchall()
    upload_status = conn.execute(
        """
        SELECT COUNT(CASE WHEN c.status = 'uploading' THEN 1 END) AS incomplete,
               COUNT(CASE WHEN c.status = 'failed' THEN 1 END) AS failed,
               COUNT(CASE WHEN c.status NOT IN ('uploading', 'failed')
                          AND (c.wrapped_consent = 0 OR c.uploaded_at IS NULL)
                     THEN 1 END) AS older
        FROM clips c JOIN contributors ct ON ct.id = c.contributor_id
        WHERE ct.event_id = ? AND ct.firebase_uid = ? AND c.status != 'withdrawn'
        """,
        (event["id"], identity.uid),
    ).fetchone()
    placements = clip_placements(request.app.state.db_path.parent, event["id"])
    response.headers["Cache-Control"] = "private, no-store"
    enabled = request.app.state.wrapped_recognition or event["cutoff"] is not None
    snapshot = json.loads(event["snapshot"]) if rows and event["snapshot"] else None
    artists = rankings(rows, "artists", placements=placements)
    return {
        "event": event["name"],
        "enabled": enabled,
        "clip_count": len(rows),
        "upload_status": dict(upload_status),
        "pending": sum(map(pending, rows)) if enabled else 0,
        "failed": sum(row["status"] == "failed" for row in rows),
        "matched": sum(bool(json.loads(row["matches"] or "[]")) for row in rows),
        "artists": artists,
        "tracks": track_rankings(rows, placements),
        "shared_favorite": shared_favorite(snapshot, rows, artists),
        "genres": rankings(rows, "genres", placements=placements),
        "festival": {key: value for key, value in snapshot.items() if not key.startswith("_")}
        if snapshot else None,
    }
