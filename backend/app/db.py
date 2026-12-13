import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request

SCHEMA = """
CREATE TABLE IF NOT EXISTS staff_blocks (
    email      TEXT PRIMARY KEY COLLATE NOCASE,
    status     TEXT NOT NULL CHECK (status IN ('suspended', 'removed')),
    changed_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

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
    -- A random id the upload page keeps in the fan's browser. It's what identifies a
    -- fan now that the page doesn't ask for an email.
    device_id        TEXT,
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

-- Staff's manual correction to where sync placed a clip (spec IV-5). Kept apart from the
-- sync result so running sync again doesn't lose it. A clip with no row has no nudge.
CREATE TABLE IF NOT EXISTS clip_nudges (
    clip_id     TEXT PRIMARY KEY REFERENCES clips(id) ON DELETE CASCADE,
    nudge_ms    INTEGER NOT NULL CHECK (nudge_ms BETWEEN -200 AND 200),
    updated_at  TEXT NOT NULL
);

-- One row per request to make an event's video. The newest 'done' row is the video shown.
CREATE TABLE IF NOT EXISTS renders (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     INTEGER NOT NULL REFERENCES events(id),
    status       TEXT NOT NULL,  -- queued, running, review, done, failed, cancelled
    -- auto: made without staff. manual, mix: stops in 'review' for staff to choose segments.
    mode         TEXT NOT NULL DEFAULT 'auto',
    -- JSON, once the segments to choose from are made: moment, reference clip, slot count.
    plan         TEXT,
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
"""

# Event setup (a staff screen) isn't built yet, so the database always has one demo
# event. It's fictional: the app shouldn't name a real festival.
DEMO_EVENT = ("Festival Main Stage", "FestivalMainStage")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    # Each request has its own connection, but FastAPI may open it in a worker thread
    # and use it on the event loop, so the same-thread check is turned off.
    conn = sqlite3.connect(path, check_same_thread=False)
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


def init(path: Path) -> None:
    with closing(connect(path)) as conn:
        conn.executescript(SCHEMA)
        _upgrade_contributors(conn)
        clip_columns = {row["name"] for row in conn.execute("PRAGMA table_info(clips)")}
        for column in ("preview_key", "audio_key"):
            if column not in clip_columns:
                conn.execute(f"ALTER TABLE clips ADD COLUMN {column} TEXT")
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
