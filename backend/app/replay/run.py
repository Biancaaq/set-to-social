"""Make an event's replay from the command line, without the staff screens.

    uv run python -m app.replay.run <hashtag> [--data-dir DIR] [--skip-sync] [--only CLIP ...]
        [--hide CLIP ...] [--unhide CLIP ...] [--publish]

Runs sync (unless --skip-sync), names the songs with the recognition service set in the
repository's .env, prints the lineup, and with --publish makes the replay public.
"""

import argparse
import sys
from contextlib import closing
from pathlib import Path

from dotenv import load_dotenv

from app import db
from app.replay import recognize
from app.replay.build import NothingToBuild, build_replay
from app.replay.recognize import RecognizerError
from app.settings import BACKEND_DIR, data_dir
from app.sync.report import run_event_sync


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("hashtag")
    parser.add_argument("--data-dir", type=Path, help="default: SETTOSOCIAL_DATA_DIR")
    parser.add_argument("--skip-sync", action="store_true", help="use the saved sync")
    parser.add_argument(
        "--only",
        nargs="+",
        metavar="CLIP",
        help="use just these clips (the start of each id is enough)",
    )
    parser.add_argument(
        "--hide",
        nargs="+",
        metavar="CLIP",
        help="keep these clips out of the replay (they stay uploaded and synced)",
    )
    parser.add_argument(
        "--unhide", nargs="+", metavar="CLIP", help="put hidden clips back in"
    )
    parser.add_argument("--publish", action="store_true", help="make the replay public")
    args = parser.parse_args(argv)

    load_dotenv(BACKEND_DIR.parent / ".env")
    root = args.data_dir or data_dir()
    db.init(root / "app.db")
    with closing(db.connect(root / "app.db")) as conn:
        event = conn.execute(
            "SELECT id, name FROM events WHERE hashtag = ?", (args.hashtag.lstrip("#"),)
        ).fetchone()
        if event is None:
            print(f"No event with hashtag {args.hashtag}.", file=sys.stderr)
            return 1

    for prefixes, value in ((args.hide, 1), (args.unhide, 0)):
        if prefixes:
            with closing(db.connect(root / "app.db")) as conn:
                done = sum(
                    conn.execute(
                        "UPDATE clips SET replay_hidden = ? WHERE id LIKE ?",
                        (value, prefix.lower() + "%"),
                    ).rowcount
                    for prefix in prefixes
                )
                conn.commit()
            print(f"{'Hid' if value else 'Showed'} {done} clip(s).")

    only = None
    if args.only:
        with closing(db.connect(root / "app.db")) as conn:
            only = {
                r["id"]
                for prefix in args.only
                for r in conn.execute(
                    "SELECT id FROM clips WHERE id LIKE ?", (prefix.lower() + "%",)
                )
            }
        print(f"Using {len(only)} clip(s) of {len(args.only)} asked for.")

    try:
        if not args.skip_sync:
            print("Syncing the clips...", flush=True)
            report = run_event_sync(root, event["id"], only=only)
            alone = sum(1 for u in report["unsynced"] if u.get("alone"))
            print(
                f"  {len(report['groups'])} synced group(s), {alone} clip(s) filmed alone"
            )
        recognizer = recognize.from_env()
        print(
            "Naming the songs with",
            type(recognizer).__name__ if recognizer else "nothing (no service set up)",
            flush=True,
        )
        build_replay(root, event["id"], recognizer)
    except (NothingToBuild, RecognizerError) as e:
        print(e, file=sys.stderr)
        return 1

    with closing(db.connect(root / "app.db")) as conn:
        for s in conn.execute(
            "SELECT group_id, start_s, end_s, artist, title FROM segments"
            " WHERE event_id = ? ORDER BY group_id, start_s",
            (event["id"],),
        ):
            name = (
                f"{s['artist'] or '(artist unknown)'} - {s['title']}"
                if s["title"]
                else "(not recognised)"
            )
            print(
                f"  group {s['group_id']:>9}  {s['start_s']:6.1f}-{s['end_s']:6.1f} s  {name}"
            )
        if args.publish:
            conn.execute(
                "UPDATE events SET replay_published = 1 WHERE id = ?", (event["id"],)
            )
            conn.commit()
            print(f"Published: /events/{args.hashtag.lstrip('#')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
