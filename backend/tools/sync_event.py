"""Sync every clip of an event from the command line and save the result.

Run: uv run --directory backend python -m tools.sync_event [--event-id 1]

The staff screen does the same with its "Run sync" button. This is for scripts and for
watching the progress in a terminal.
"""

import argparse
import time

from app import settings
from app.sync.report import result_path, run_event_sync


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--event-id", type=int, default=1)
    args = parser.parse_args()

    root = settings.data_dir()
    started = time.time()
    report = run_event_sync(
        root,
        args.event_id,
        progress=lambda i, n: print(f"\rmatching pairs {i}/{n}", end=""),
    )
    print(f"\ndone in {time.time() - started:.0f} s")
    for group in report["groups"]:
        print(
            f"group {group['id']}: {len(group['clips'])} clips, {group['duration']:.0f} s"
        )
    print(
        f"{len(report['unsynced'])} clips unsynced, {len(report['conflicts'])} conflicts"
    )
    print(f"saved {result_path(root, args.event_id)}")


if __name__ == "__main__":
    main()
