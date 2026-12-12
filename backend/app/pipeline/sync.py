"""Where each clip sits on the music's timeline (spec IV).

Audio sync isn't built yet. Until it is, every clip is placed at the start of the
music, so the videos come out with the right cuts but angles that don't line up in
time. Replace `sync_clips` with real audio matching and set AVAILABLE to True: nothing
else needs to change.
"""

from pathlib import Path
from typing import NamedTuple

AVAILABLE = False


class Placement(NamedTuple):
    offset: float = 0.0  # timeline time at which the clip starts
    rate: float = 1.0  # timeline seconds per clip second (recorder drift)
    confidence: float = 1.0


def sync_clips(reference: Path, originals: list[Path]) -> list[Placement]:
    """One placement per original, in the same order. A placeholder for now."""
    return [Placement() for _ in originals]
