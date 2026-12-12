"""Where each clip sits on the music's timeline (spec IV).

The audio matching itself lives in `app.sync`; this is the pipeline's view of it. The
reference is the sound of one clip (there's no soundboard upload in the app yet), and
every clip is matched against it. A clip that can't be placed with confidence gets
confidence 0, so the planner leaves it out instead of putting it in the wrong place.
"""

import logging
from pathlib import Path
from typing import NamedTuple

from app.sync import Reference, load_audio, sync_clip
from app.sync.audio import AudioDecodeError

AVAILABLE = True

log = logging.getLogger(__name__)


class Placement(NamedTuple):
    offset: float = 0.0  # timeline time at which the clip starts
    rate: float = 1.0  # timeline seconds per clip second (recorder drift)
    confidence: float = 1.0


NOT_PLACED = Placement(confidence=0.0)


def sync_clips(reference: Path, originals: list[Path]) -> list[Placement]:
    """One placement per original, in the same order."""
    music = Reference(load_audio(reference))
    placements = []
    for path in originals:
        try:
            result = sync_clip(music, load_audio(path))
        except AudioDecodeError as e:
            log.warning("sync: could not read the sound of %s: %s", path.name, e)
            placements.append(NOT_PLACED)
            continue
        if result.status != "synced" or result.offset_s is None:
            log.info("sync: %s left out: %s", path.name, result.reason)
            placements.append(NOT_PLACED)
            continue
        placements.append(
            Placement(
                offset=result.offset_s,
                rate=1 + (result.drift_ppm or 0.0) * 1e-6,
                confidence=result.confidence,
            )
        )
    return placements
