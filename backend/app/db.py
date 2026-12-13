import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request

from app.lock import lock_file

SCHEMA = """
CREATE TABLE IF NOT EXISTS audience_preferences (
    uid              TEXT PRIMARY KEY NOT NULL,
    age_band         TEXT CHECK (age_band IN ('18-24', '25-34', '35-44', '45-54', '55-64', '65+')),
    marketing_opt_in INTEGER NOT NULL CHECK (marketing_opt_in IN (0, 1)),
    updated_at       TEXT NOT NULL,
    consent_version  TEXT,
    consented_at     TEXT,
    CHECK (
        (marketing_opt_in = 0 AND consent_version IS NULL AND consented_at IS NULL)
        OR (marketing_opt_in = 1 AND consent_version IS NOT NULL AND consented_at IS NOT NULL)
    )
);

CREATE TABLE IF NOT EXISTS staff_blocks (
    email      TEXT PRIMARY KEY COLLATE NOCASE,
    status     TEXT NOT NULL CHECK (status IN ('suspended', 'removed')),
    changed_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fan_video_sessions (
    token_hash TEXT PRIMARY KEY,
    firebase_uid TEXT NOT NULL,
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS fan_video_sessions_expiry ON fan_video_sessions (expires);

CREATE TABLE IF NOT EXISTS instagram_participants (
    igsid TEXT PRIMARY KEY,
    username TEXT NOT NULL,
    last_mention_at TEXT,
    registered_at TEXT
);

CREATE TABLE IF NOT EXISTS instagram_reply (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    message TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS staff_sessions (
    token_hash TEXT PRIMARY KEY,
    uid        TEXT NOT NULL,
    email      TEXT NOT NULL,
    expires    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS staff_sessions_by_expiry ON staff_sessions (expires);

CREATE TABLE IF NOT EXISTS staff_grants (
    email      TEXT PRIMARY KEY COLLATE NOCASE,
    role       TEXT NOT NULL CHECK (role IN ('user', 'admin')),
    granted_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    hashtag     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    status      TEXT NOT NULL DEFAULT 'open',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contributors (
    id               INTEGER PRIMARY KEY,
    event_id         INTEGER NOT NULL REFERENCES events(id),
    -- Browser ID scoped to the verified account for resumable uploads.
    device_id        TEXT,
    firebase_uid     TEXT,
    email            TEXT COLLATE NOCASE,
    handle           TEXT,
    handle_platform  TEXT,
    role             TEXT NOT NULL DEFAULT 'fan',
    consent_version  TEXT,
    consented_at     TEXT,
    created_at       TEXT NOT NULL,
    UNIQUE (event_id, device_id)
);

CREATE TABLE IF NOT EXISTS clips (
    id              TEXT PRIMARY KEY,
    contributor_id  INTEGER NOT NULL REFERENCES contributors(id),
    original_name   TEXT NOT NULL,
    size_bytes      INTEGER NOT NULL,
    storage_key     TEXT NOT NULL,
    duration_s      REAL,
    status          TEXT NOT NULL,
    failure_reason  TEXT,
    token_hash      TEXT NOT NULL,
    preview_key     TEXT,
    audio_key       TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS clips_by_contributor ON clips (contributor_id);

CREATE TABLE IF NOT EXISTS wrapped_events (
    event_id INTEGER PRIMARY KEY REFERENCES events(id),
    cutoff INTEGER NOT NULL,
    snapshot TEXT
);

-- A remote scan can serve many clips when they share the same reference audio.
CREATE TABLE IF NOT EXISTS music_scans (
    key TEXT PRIMARY KEY,
    container TEXT NOT NULL,
    region TEXT NOT NULL,
    remote_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    matches TEXT NOT NULL DEFAULT '[]',
    due INTEGER NOT NULL DEFAULT 0,
    attempts INTEGER NOT NULL DEFAULT 0,
    submitted_at INTEGER
);

CREATE TABLE IF NOT EXISTS wrapped_clips (
    clip_id TEXT PRIMARY KEY REFERENCES clips(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    matches TEXT NOT NULL DEFAULT '[]',
    completed_at INTEGER
);

-- Staff's manual correction to where sync placed a clip (spec IV-5). Kept apart from the
-- sync result so running sync again doesn't lose it. A clip with no row has no nudge.
CREATE TABLE IF NOT EXISTS clip_nudges (
    clip_id     TEXT PRIMARY KEY REFERENCES clips(id) ON DELETE CASCADE,
    nudge_ms    INTEGER NOT NULL CHECK (nudge_ms BETWEEN -200 AND 200),
    updated_at  TEXT NOT NULL
);

-- One row per video of an event: first a draft ('review'), which staff can change, then
-- queued to be made, then finished. An event can have several of each at once.
CREATE TABLE IF NOT EXISTS renders (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     INTEGER NOT NULL REFERENCES events(id),
    status       TEXT NOT NULL,  -- review, queued, running, done, failed, cancelled
    -- No longer read. Videos made before there were drafts are 'auto', with no segments.
    mode         TEXT NOT NULL DEFAULT 'auto',
    -- JSON, once the segments to choose from are made: moment, reference clip, slot count.
    plan         TEXT,
    -- 1 once staff did something with a draft, so preparing again leaves it alone.
    touched      INTEGER NOT NULL DEFAULT 0,
    queued_at    TEXT,
    stage        TEXT,
    error        TEXT,
    video_key    TEXT,
    details      TEXT,           -- JSON: caption, length, the clips in the video
    created_at   TEXT NOT NULL,
    finished_at  TEXT
);

-- The segments offered to staff for one video: up to a few cameras for each slot (a
-- stretch between two cuts), of which the video takes one. Times are in seconds.
CREATE TABLE IF NOT EXISTS candidates (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    render_id     INTEGER NOT NULL REFERENCES renders(id),
    slot          INTEGER NOT NULL,   -- position in the video, from 0
    clip_id       TEXT NOT NULL REFERENCES clips(id),
    contributor   TEXT NOT NULL,      -- the planner's camera key
    start_s       REAL NOT NULL,      -- timeline time (the music's clock)
    end_s         REAL NOT NULL,
    clip_start_s  REAL NOT NULL,      -- the same, in the clip's own time, for previews
    clip_end_s    REAL NOT NULL,
    crop_x        REAL NOT NULL,
    transition    TEXT NOT NULL,      -- JSON: how the slot begins
    is_drop       INTEGER NOT NULL,
    score         REAL NOT NULL,
    reasons       TEXT NOT NULL,      -- JSON list
    suggested     INTEGER NOT NULL,   -- 1: the automatic edit's pick
    decision      TEXT                -- keep, reject, or NULL: not decided yet
);

CREATE INDEX IF NOT EXISTS candidates_by_render ON candidates (render_id, slot);

-- The concert replay's lineup: who plays what, and when. Times are seconds on the
-- timeline of one sync group (a stretch of footage the clips share a clock for).
CREATE TABLE IF NOT EXISTS segments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    INTEGER NOT NULL REFERENCES events(id),
    group_id    INTEGER NOT NULL,
    start_s     REAL NOT NULL,
    end_s       REAL NOT NULL,
    artist      TEXT,
    title       TEXT,
    -- recognized: a music recognition service named it. staff: typed in by staff, and
    -- never replaced by a rebuild. unknown: nothing recognised it.
    source      TEXT NOT NULL CHECK (source IN ('recognized', 'staff', 'unknown')),
    created_at  TEXT NOT NULL,
    -- Which clips make up the group, so a lineup follows its footage when sync
    -- numbers the groups differently the next time.
    group_key   TEXT
);

CREATE INDEX IF NOT EXISTS segments_by_event ON segments (event_id, group_id, start_s);

-- The last attempt to post a finished video to each platform (app.publish).
CREATE TABLE IF NOT EXISTS posts (
    render_id   INTEGER NOT NULL REFERENCES renders(id),
    platform    TEXT NOT NULL,  -- instagram, tiktok
    status      TEXT NOT NULL,  -- posting, done, failed
    error       TEXT,
    url         TEXT,           -- where it is, if the platform says
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (render_id, platform)
);

-- What the worker did by itself for an event (app.prepare): one row for the sync and one
-- for the drafts, with what each was made from.
CREATE TABLE IF NOT EXISTS preparations (
    event_id    INTEGER NOT NULL REFERENCES events(id),
    step        TEXT NOT NULL,  -- sync, drafts
    status      TEXT NOT NULL,  -- running, done, failed
    inputs      TEXT NOT NULL,
    done        INTEGER NOT NULL DEFAULT 0,
    total       INTEGER NOT NULL DEFAULT 0,
    stage       TEXT,
    error       TEXT,
    updated_at  TEXT NOT NULL,
    PRIMARY KEY (event_id, step)
);

-- Written by the worker every few seconds, so the staff screens can say when none runs.
CREATE TABLE IF NOT EXISTS worker_heartbeat (
    id          INTEGER PRIMARY KEY CHECK (id = 1),
    beat_at     INTEGER NOT NULL,  -- seconds since 1970
    has_ffmpeg  INTEGER NOT NULL
);
"""

# Event setup (a staff screen) isn't built yet, so the database always has one demo
# event. It's fictional: the app shouldn't name a real festival.
DEMO_EVENT = ("Festival Main Stage", "FestivalMainStage")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    # Each request has its own connection, but FastAPI may open it in a worker thread
    # and use it on the event loop, so the same-thread check is turned off. The API and
    # the worker both write, so a locked database is waited for.
    conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _upgrade_contributors(conn: sqlite3.Connection) -> None:
    """Brings a contributors table made by an earlier version of this code up to date.

    Earlier versions required an email and consent, and had no device id. SQLite can't
    change those constraints in place, so the table is copied into a new one with the
    current definition, keeping its ids so clips still point to it.
    """
    columns = {
        row["name"]: row for row in conn.execute("PRAGMA table_info(contributors)")
    }
    current = (
        "device_id" in columns
        and not columns["email"]["notnull"]
        and not columns["consent_version"]["notnull"]
    )
    if current:
        return
    after = SCHEMA.split("CREATE TABLE IF NOT EXISTS contributors", 1)[1]
    table = after.split(";", 1)[0]
    copied = ", ".join(name for name in columns if name != "device_id")
    conn.executescript(f"""
        PRAGMA foreign_keys = OFF;
        BEGIN;
        CREATE TABLE contributors_new {table};
        INSERT INTO contributors_new ({copied}) SELECT {copied} FROM contributors;
        DROP TABLE contributors;
        ALTER TABLE contributors_new RENAME TO contributors;
        COMMIT;
        PRAGMA foreign_keys = ON;
    """)


# A worker that hasn't been heard from for this long isn't running.
HEARTBEAT_TIMEOUT_S = 15


def worker_state(conn: sqlite3.Connection) -> tuple[bool, bool]:
    """Whether a worker is running, and whether it has ffmpeg."""
    row = conn.execute("SELECT * FROM worker_heartbeat").fetchone()
    if row is None or time.time() - row["beat_at"] > HEARTBEAT_TIMEOUT_S:
        return False, False
    return True, bool(row["has_ffmpeg"])


def init(path: Path) -> None:
    """Creates or upgrades the database. The API and the worker both call this as they
    start, so only one of them does it at a time."""
    with lock_file(path.with_name(f"{path.name}.lock"), wait=True):
        _init(path)


def _init(path: Path) -> None:
    with closing(connect(path)) as conn:
        # Lets one process read while the other writes. Stays on in the database file.
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _upgrade_contributors(conn)
        contributor_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(contributors)")
        }
        if "instagram_igsid" not in contributor_columns:
            conn.execute("ALTER TABLE contributors ADD COLUMN instagram_igsid TEXT")
        if "firebase_uid" not in contributor_columns:
            conn.execute("ALTER TABLE contributors ADD COLUMN firebase_uid TEXT")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS contributors_firebase_uid ON contributors (firebase_uid)"
        )
        clip_columns = {row["name"] for row in conn.execute("PRAGMA table_info(clips)")}
        for column in ("preview_key", "audio_key"):
            if column not in clip_columns:
                conn.execute(f"ALTER TABLE clips ADD COLUMN {column} TEXT")
        if "wrapped_consent" not in clip_columns:
            conn.execute(
                "ALTER TABLE clips ADD COLUMN wrapped_consent INTEGER NOT NULL DEFAULT 0"
            )
        if "uploaded_at" not in clip_columns:
            conn.execute("ALTER TABLE clips ADD COLUMN uploaded_at INTEGER")
        # renders made before staff could choose segments have neither column.
        render_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(renders)")
        }
        if "mode" not in render_columns:
            conn.execute(
                "ALTER TABLE renders ADD COLUMN mode TEXT NOT NULL DEFAULT 'auto'"
            )
        event_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(events)")
        }
        segment_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(segments)")
        }
        if "group_key" not in segment_columns:
            conn.execute("ALTER TABLE segments ADD COLUMN group_key TEXT")
        if "replay_hidden" not in clip_columns:
            # Staff keeps a clip out of the replay without withdrawing it.
            conn.execute(
                "ALTER TABLE clips ADD COLUMN replay_hidden INTEGER NOT NULL DEFAULT 0"
            )
        if "replay_published" not in event_columns:
            # Fans' footage is shown to the public only once staff publishes the replay.
            conn.execute(
                "ALTER TABLE events ADD COLUMN replay_published INTEGER NOT NULL DEFAULT 0"
            )
        if "plan" not in render_columns:
            conn.execute("ALTER TABLE renders ADD COLUMN plan TEXT")
        # renders made before there were drafts have neither of these.
        if "queued_at" not in render_columns:
            conn.execute("ALTER TABLE renders ADD COLUMN queued_at TEXT")
        if "touched" not in render_columns:
            conn.execute(
                "ALTER TABLE renders ADD COLUMN touched INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute(
                "UPDATE renders SET touched = 1 WHERE id IN"
                " (SELECT render_id FROM candidates WHERE decision IS NOT NULL)"
            )
            # Videos without segments: the worker can't make the waiting ones any
            # more, and the failed ones have nothing to reopen.
            conn.execute(
                "UPDATE renders SET status = 'cancelled' WHERE plan IS NULL"
                " AND status IN ('queued', 'running', 'failed')"
            )
        # Seeded by hashtag rather than only into an empty database, so a database
        # made before the demo event was renamed gets the current one too.
        if not conn.execute(
            "SELECT 1 FROM events WHERE hashtag = ?", (DEMO_EVENT[1],)
        ).fetchone():
            conn.execute(
                "INSERT INTO events (name, hashtag, created_at) VALUES (?, ?, ?)",
                (*DEMO_EVENT, now()),
            )
        conn.commit()


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    """One connection per request. Handlers commit explicitly."""
    conn = connect(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()
