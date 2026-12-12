import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi import Request

SCHEMA = """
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
"""

# Event setup (a staff screen) isn't built yet, so the database always has one demo
# event. It's fictional: the app shouldn't name a real festival.
DEMO_EVENT = ("DemoFest Main Stage", "DemoFestMainStage")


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
