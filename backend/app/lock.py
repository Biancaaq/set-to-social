"""A lock between processes, held on a file. Works on Windows and Linux.

The system releases it when the process that holds it ends, however it ends, so a
crash never leaves a lock behind.
"""

import sys
import time
from pathlib import Path
from typing import BinaryIO


def lock_file(path: Path, *, wait: bool = False) -> BinaryIO | None:
    """Holds the lock until the returned file is closed. None if another process has
    it and `wait` is False."""
    handle = path.open("ab")
    while True:
        try:
            if sys.platform == "win32":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return handle
        except OSError:
            if not wait:
                handle.close()
                return None
            time.sleep(0.1)
