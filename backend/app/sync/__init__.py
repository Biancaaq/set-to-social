"""Multi-camera sync (spec section IV): place clips on the event timeline by audio."""

from app.sync.audio import SAMPLE_RATE, AudioDecodeError, load_audio
from app.sync.engine import (
    Reference,
    SyncConfig,
    SyncResult,
    effective_offset,
    sync_clip,
)

__all__ = [
    "SAMPLE_RATE",
    "AudioDecodeError",
    "Reference",
    "SyncConfig",
    "SyncResult",
    "effective_offset",
    "load_audio",
    "sync_clip",
]
