"""A finished video as a project to keep editing in Premiere Pro or DaVinci Resolve.

A zip with a Final Cut Pro 7 XML timeline, which both programs import, and its media: the
whole original of every clip in the video, so each cut can be moved, and the finished
video, whose sound is the timeline's audio. Effects are drawn by our renderer, so they
can't be handed over: each is a marker on the cut it belongs to.
"""

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from xml.etree import ElementTree as ET

from app.pipeline.media import VideoInfo

Target = Literal["premiere", "davinci"]
NAMES: dict[Target, str] = {
    "premiere": "Premiere Pro",
    "davinci": "DaVinci Resolve",
}
HOW_TO: dict[Target, str] = {
    "premiere": "In Premiere Pro: File > Import, pick {xml}. If it asks for a file,\n"
    "point it at the media folder; it finds the others there.",
    "davinci": "In DaVinci Resolve: open or create a project first (the Project\n"
    "Manager's Import button won't take this file). Then File > Import > Timeline,\n"
    "pick {xml} and press Ok. When it says clips were not found, press Yes and\n"
    "pick the media folder.",
}
FPS = 30
WIDTH, HEIGHT = 1080, 1920


@dataclass(frozen=True)
class Cut:
    """One stretch of the timeline, showing one clip."""

    path: Path  # the original
    info: VideoInfo
    start: float  # seconds into the video
    end: float
    source: float  # where in the clip it begins, in clip seconds
    rate: float  # timeline seconds per clip second
    crop_x: float  # subject center, share of frame width
    effect: str  # how it begins: "cut" for nothing special


def _frames(seconds: float) -> str:
    return str(round(seconds * FPS))


def _add(parent: ET.Element, tag: str, text: object = None, **attrs: str) -> ET.Element:
    element = ET.SubElement(parent, tag, attrs)
    if text is not None:
        element.text = str(text)
    return element


def _rate(parent: ET.Element) -> None:
    rate = _add(parent, "rate")
    _add(rate, "timebase", FPS)
    _add(rate, "ntsc", "FALSE")


def _file(
    item: ET.Element,
    seen: dict[str, str],
    name: str,
    seconds: float,
    size: tuple[int, int] | None,
    audio: bool,
) -> None:
    """The media of a clip item: described once, then referred to by its id."""
    if name in seen:
        _add(item, "file", id=seen[name])
        return
    seen[name] = f"file-{len(seen) + 1}"
    file = _add(item, "file", id=seen[name])
    _add(file, "name", name)
    _add(file, "pathurl", f"media/{name}")
    _rate(file)
    _add(file, "duration", _frames(seconds))
    media = _add(file, "media")
    if size:
        sample = _add(_add(media, "video"), "samplecharacteristics")
        _add(sample, "width", size[0])
        _add(sample, "height", size[1])
    if audio:
        _add(_add(media, "audio"), "channelcount", 2)


def _motion(item: ET.Element, cut: Cut) -> None:
    """Fills the vertical frame with the clip, around its subject."""
    width, height = cut.info.width, cut.info.height
    scale = max(WIDTH / width, HEIGHT / height)
    spare = width * scale - WIDTH  # pixels of the clip outside the frame
    shift = min(max((0.5 - cut.crop_x) * width * scale, -spare / 2), spare / 2)

    effect = _add(_add(item, "filter"), "effect")
    _add(effect, "name", "Basic Motion")
    _add(effect, "effectid", "basic")
    _add(effect, "effectcategory", "motion")
    _add(effect, "effecttype", "motion")
    _add(effect, "mediatype", "video")
    parameter = _add(effect, "parameter")
    _add(parameter, "parameterid", "scale")
    _add(parameter, "name", "Scale")
    _add(parameter, "value", f"{scale * 100:.3f}")
    parameter = _add(effect, "parameter")
    _add(parameter, "parameterid", "center")
    _add(parameter, "name", "Center")
    value = _add(parameter, "value")
    _add(value, "horiz", f"{shift / WIDTH:.5f}")
    _add(value, "vert", 0)


def _clip_item(
    track: ET.Element,
    number: str,
    name: str,
    start: float,
    end: float,
    source: float,
    seconds: float,
) -> ET.Element:
    item = _add(track, "clipitem", id=f"clipitem-{number}")
    _add(item, "name", name)
    _add(item, "enabled", "TRUE")
    _add(item, "duration", _frames(seconds))
    _rate(item)
    _add(item, "start", _frames(start))
    _add(item, "end", _frames(end))
    _add(item, "in", _frames(source))
    # Counted from `in`, so both are exactly as long as the place on the timeline.
    length = round(end * FPS) - round(start * FPS)
    _add(item, "out", round(source * FPS) + length)
    return item


def names_for(cuts: list[Cut]) -> dict[Path, str]:
    """A short, unique file name in the zip for each original."""
    out: dict[Path, str] = {}
    for cut in cuts:
        if cut.path not in out:
            out[cut.path] = f"clip{len(out) + 1:02d}{cut.path.suffix.lower()}"
    return out


def timeline_xml(title: str, cuts: list[Cut], finished_name: str) -> bytes:
    names = names_for(cuts)
    seconds = max(c.end for c in cuts)
    root = ET.Element("xmeml", version="5")
    sequence = _add(root, "sequence", id="sequence-1")
    _add(sequence, "name", title)
    _add(sequence, "duration", _frames(seconds))
    _rate(sequence)
    media = _add(sequence, "media")

    video = _add(media, "video")
    sample = _add(_add(video, "format"), "samplecharacteristics")
    _rate(sample)
    _add(sample, "width", WIDTH)
    _add(sample, "height", HEIGHT)
    _add(sample, "pixelaspectratio", "square")
    track = _add(video, "track")
    seen: dict[str, str] = {}
    for n, cut in enumerate(cuts, 1):
        name = names[cut.path]
        item = _clip_item(
            track, str(n), name, cut.start, cut.end, cut.source, cut.info.duration
        )
        if abs(cut.rate - 1) > 1e-4:  # a phone clock that drifts
            _speed(item, cut.rate)
        size = (cut.info.width, cut.info.height)
        _file(item, seen, name, cut.info.duration, size, cut.info.has_audio)
        _motion(item, cut)

    audio = _add(media, "audio")
    for channel in (1, 2):
        item = _clip_item(
            _add(audio, "track"),
            f"audio-{channel}",
            finished_name,
            0,
            seconds,
            0,
            seconds,
        )
        _file(item, seen, finished_name, seconds, (WIDTH, HEIGHT), True)
        source = _add(item, "sourcetrack")
        _add(source, "mediatype", "audio")
        _add(source, "trackindex", channel)

    for cut in cuts:
        if cut.effect != "cut":
            marker = _add(sequence, "marker")
            _add(marker, "name", cut.effect)
            _add(marker, "comment", f"The video has a {cut.effect} transition here.")
            _add(marker, "in", _frames(cut.start))
            _add(marker, "out", -1)

    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + ET.tostring(
        root, encoding="utf-8"
    )


def _speed(item: ET.Element, rate: float) -> None:
    effect = _add(_add(item, "filter"), "effect")
    _add(effect, "name", "Time Remap")
    _add(effect, "effectid", "timeremap")
    _add(effect, "effecttype", "motion")
    _add(effect, "mediatype", "video")
    parameter = _add(effect, "parameter")
    _add(parameter, "parameterid", "speed")
    _add(parameter, "name", "speed")
    _add(parameter, "value", f"{100 / rate:.4f}")


def write_package(
    out: Path,
    target: Target,
    title: str,
    cuts: list[Cut],
    finished: Path,
    caption: str,
) -> None:
    """The zip. Video is already compressed, so nothing is compressed again."""
    xml_name = f"{title}.xml"
    readme = (
        f"{title}, for {NAMES[target]}\n\n"
        f"Unzip everything first, keeping the media folder beside {xml_name}.\n"
        f"{HOW_TO[target].format(xml=xml_name)}\n\n"
        "The timeline is 1080x1920 at 30 fps. Its sound comes from finished.mp4, the\n"
        "video as made. Transitions and looks aren't carried over: markers show where\n"
        "the transitions were. Check the framing of each clip after importing.\n\n"
        f"Caption:\n{caption}\n"
    )
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as package:
        package.writestr(xml_name, timeline_xml(title, cuts, "finished.mp4"))
        package.writestr("README.txt", readme)
        package.write(finished, "media/finished.mp4")
        for path, name in names_for(cuts).items():
            package.write(path, f"media/{name}")
