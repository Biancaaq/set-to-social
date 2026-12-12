"""Reads the duration of an MP4 or MOV file without ffmpeg.

Both formats are made of boxes ("atoms"): a 4-byte size, a 4-byte type, then the
content. The duration is in the `mvhd` box inside `moov`. Phones often write `moov`
after the video data, so the top-level boxes are walked by seeking, not read whole.
"""

import struct
from pathlib import Path

# Box types a valid MP4/MOV file can start with.
_FIRST_BOXES = {b"ftyp", b"wide", b"free", b"skip", b"mdat", b"moov", b"pnot"}


class NotAVideo(ValueError):
    pass


def read_duration(path: Path) -> float:
    """Duration in seconds. Raises NotAVideo if the file isn't a readable MP4/MOV."""
    with path.open("rb") as f:
        end = path.stat().st_size
        first = True
        for box_type, content_start, box_end in _boxes(f, 0, end):
            if first and box_type not in _FIRST_BOXES:
                raise NotAVideo("Not an MP4 or MOV file")
            first = False
            if box_type == b"moov":
                for child_type, child_start, _ in _boxes(f, content_start, box_end):
                    if child_type == b"mvhd":
                        return _mvhd_duration(f, child_start)
                raise NotAVideo("The file has no movie header")
    raise NotAVideo("The file has no movie data")


def _boxes(f, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        size, box_type = struct.unpack(">I4s", f.read(8))
        header = 8
        if size == 1:
            size = struct.unpack(">Q", f.read(8))[0]
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            raise NotAVideo("The file is damaged or incomplete")
        yield box_type, pos + header, pos + size
        pos += size


def _mvhd_duration(f, start: int) -> float:
    f.seek(start)
    version = f.read(4)[0]
    if version == 1:
        _, _, timescale, duration = struct.unpack(">QQIQ", f.read(28))
    else:
        _, _, timescale, duration = struct.unpack(">IIII", f.read(16))
    if timescale == 0:
        raise NotAVideo("The movie header has no timescale")
    return duration / timescale
