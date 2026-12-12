"""Build a multi-phone test event from real festival clips and real dance music.

Run: uv run --directory backend python -m tools.simulate_event [--timecode]
Needs testdata/raw (see fetch_footage). Writes testdata/event/ or testdata/event_timecode/.

Each phone gets its own start, recorder drift, orientation, codec, variable frame rate and
phone-like sound. --timecode paints the timeline time into every frame as black and white
stripes, so tools.check_videos can measure the sync of a finished video frame by frame.
"""

import argparse
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, sosfilt

from app.pipeline.models import Event, SetlistItem, SyncedClip

ROOT = Path(__file__).resolve().parents[2] / "testdata"
RATE = 48000
FPS = 30
CODE_BITS = 16
SONG_2_LENGTH = 90.0


@dataclass
class Phone:
    id: str
    source: str
    person: str
    offset: float
    drift_ppm: float = 0
    distance_m: float = 15
    portrait: bool = False
    hdr: bool = False
    hevc: bool = False
    vfr: bool = False
    spoil: str = ""  # extra ffmpeg filter that ruins the picture
    confidence: float = 0.95
    sync_error: float = 0.0  # wrong offset reported by "sync"


PHONES = json.loads((Path(__file__).parent / "phones.json").read_text(encoding="utf-8"))


def ffmpeg(*args: object) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def read_audio(path: Path, channels: int = 2) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(channels)]
        + ["-ar", str(RATE), "-"],
        check=True,
        capture_output=True,
    ).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, channels)


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "csv=p=0",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return float(out)


def has_audio(path: Path) -> bool:
    command = ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries"]
    command += ["stream=index", "-of", "csv=p=0", str(path)]
    return bool(
        subprocess.run(
            command, check=True, capture_output=True, text=True
        ).stdout.strip()
    )


def phone_sound(
    reference: np.ndarray, phone: Phone, length: float, rng: np.random.Generator
) -> np.ndarray:
    """What this phone would record: late, boomy, no deep bass, squashed, with real crowd."""
    clip_time = np.arange(int(length * RATE)) / RATE
    position = (phone.offset + clip_time * (1 + phone.drift_ppm * 1e-6)) * RATE
    position -= phone.distance_m / 343 * RATE
    mono = reference.mean(axis=1)
    sound = np.interp(position, np.arange(len(mono)), mono, left=0, right=0)
    tail = rng.normal(size=int(0.8 * RATE)) * np.exp(
        -np.arange(int(0.8 * RATE)) / (0.2 * RATE)
    )
    sound = sound + 0.5 * fftconvolve(sound, tail / np.linalg.norm(tail))[: len(sound)]
    sound = sosfilt(butter(2, [120, 9000], "bandpass", fs=RATE, output="sos"), sound)
    sound = np.tanh(3 * sound / (np.abs(sound).max() + 1e-9))
    source = ROOT / "raw" / f"{phone.source}.webm"
    if has_audio(source):
        crowd = read_audio(source, 1)[:, 0]
        crowd = np.resize(crowd, len(sound)) / (np.abs(crowd).max() + 1e-9)
        sound = sound + 0.15 * crowd
    return (0.8 * sound / (np.abs(sound).max() + 1e-9)).astype(np.float32)


def paint_time(frame: np.ndarray, timeline_time: float) -> None:
    """Full-width stripes in the middle 40%, so any horizontal crop still shows them."""
    value = round(timeline_time * 100)
    value ^= value >> 1  # Gray code: a misread edge is off by one, not by a lot
    top, height = int(frame.shape[0] * 0.3), int(frame.shape[0] * 0.4)
    for bit in range(CODE_BITS):
        rows = slice(
            top + height * bit // CODE_BITS,
            top + height * (bit + 1) // CODE_BITS,
        )
        frame[rows] = 255 if value >> (CODE_BITS - 1 - bit) & 1 else 0


def film(
    phone: Phone, reference: np.ndarray, folder: Path, timecode: bool
) -> SyncedClip:
    source = ROOT / "raw" / f"{phone.source}.webm"
    length = min(probe_duration(source), 90.0)
    rng = np.random.default_rng(sum(map(ord, phone.id)))
    width, height = (1080, 1920) if phone.portrait else (1920, 1080)
    rate = 1 + phone.drift_ppm * 1e-6

    wav = folder / f"{phone.id}.wav"
    sf.write(wav, phone_sound(reference, phone, length, rng), RATE)

    fit = f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}"
    filters = ",".join(x for x in [f"fps={FPS}", fit, phone.spoil, "format=rgb24"] if x)
    reader = subprocess.Popen(
        [
            "ffmpeg",
            "-v",
            "error",
            "-t",
            str(length),
            "-i",
            str(source),
            "-an",
            "-vf",
            filters,
        ]
        + ["-f", "rawvideo", "-"],
        stdout=subprocess.PIPE,
    )
    upright = folder / f"{phone.id}_upright.mp4"
    post = []
    if phone.portrait:
        post.append(
            "transpose=2"
        )  # stored sideways, like a phone; metadata turns it back
    if phone.vfr:
        post.append("select='gt(random(7)\\,0.15)'")
    if phone.hdr:
        post.append(
            "format=gbrp,setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr"
            ":range=pc,zscale=t=linear:npl=203,format=gbrpf32le,"
            "zscale=p=bt2020:t=arib-std-b67:m=bt2020nc:r=limited:npl=203,format=yuv420p10le"
        )
        color = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67"]
        color += ["-colorspace", "bt2020nc", "-tag:v", "hvc1"]
    else:
        post.append("scale=out_color_matrix=bt709:out_range=tv,format=yuv420p")
        color = [
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
        ]
    codec = (
        ["libx265", "-x265-params", "log-level=error"]
        if phone.hevc or phone.hdr
        else None
    )
    writer = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24"]
        + ["-s", f"{width}x{height}", "-r", str(FPS), "-i", "-", "-i", str(wav)]
        + ["-vf", ",".join(post), "-fps_mode", "vfr", "-c:v", *(codec or ["libx264"])]
        + ["-preset", "veryfast", "-crf", "18", *color, "-c:a", "aac", "-b:a", "160k"]
        + ["-shortest", str(upright)],
        stdin=subprocess.PIPE,
    )
    size = width * height * 3
    index = 0
    while len(data := reader.stdout.read(size)) == size:
        frame = np.frombuffer(data, np.uint8).reshape(height, width, 3).copy()
        if timecode:
            paint_time(frame, phone.offset + index / FPS * rate)
        writer.stdin.write(frame.tobytes())
        index += 1
    writer.stdin.close()
    if writer.wait() or reader.wait():
        raise RuntimeError(f"could not film {phone.id}")

    original = (
        folder / "clips" / f"{phone.id}.{'mov' if phone.hdr or phone.hevc else 'mp4'}"
    )
    # transpose=2 turned it counterclockwise, so the player must turn it clockwise.
    turn = ["-display_rotation", "-90"] if phone.portrait else []
    ffmpeg(*turn, "-i", upright, "-c", "copy", original)
    upright.unlink()
    wav.unlink()
    return SyncedClip(
        id=phone.id,
        contributor=f"{phone.person}@example.com",
        handle=None if phone.person == "noa" else f"@{phone.person}",
        original=original.relative_to(folder),
        proxy=Path("proxies") / f"{phone.id}.mp4",
        duration=probe_duration(original),
        offset=phone.offset + phone.sync_error,
        rate=rate,
        confidence=phone.confidence,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timecode", action="store_true")
    timecode = parser.parse_args().timecode
    folder = ROOT / ("event_timecode" if timecode else "event")
    (folder / "clips").mkdir(parents=True, exist_ok=True)

    first = read_audio(ROOT / "raw" / "music_revival.webm")
    second = read_audio(ROOT / "raw" / "music_crown.webm")[: int(SONG_2_LENGTH * RATE)]
    reference = np.concatenate([first, second])
    sf.write(folder / "reference.wav", reference, RATE, subtype="PCM_16")
    boundary = len(first) / RATE

    clips = []
    for settings in PHONES:
        phone = Phone(**settings)
        clips.append(film(phone, reference, folder, timecode))
        print(
            f"{phone.id}: {clips[-1].duration:.1f} s from {phone.offset:.1f}",
            flush=True,
        )
    event = Event(
        name="Simulated festival",
        hashtag="#SimulatedStage",
        reference_audio=Path("reference.wav"),
        setlist=[
            SetlistItem(
                artist="Jake Ryan & DSalva", song="Revival", start=0, end=boundary
            ),
            SetlistItem(artist="NEFFEX", song="Crown", start=boundary),
        ],
        clips=clips,
    )
    (folder / "event.json").write_text(
        event.model_dump_json(indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
