"""ffmpeg and ffprobe helpers: probing, the compressed copy, frame reading.

Clip time 0 is the start of a file's presentation timeline (the container start_time).
ffmpeg's input `-ss` and its output timestamps are relative to that, so no code here
ever adds or subtracts a stream's own start time.
"""

import json
import subprocess
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from app.compress import find_ffmpeg

PROXY_SHORT_SIDE = 540
PROXY_FPS = 30
HDR_TRANSFERS = {"smpte2084", "arib-std-b67"}
# PQ/HLG to SDR BT.709 in linear light. The first zscale gets the real input tags in front.
HDR_TO_SDR = (
    "zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,"
    "tonemap=tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,format=yuv420p"
)
SCALE_FLAGS = "lanczos+accurate_rnd+full_chroma_int"
KNOWN_MATRICES = ("bt709", "bt470bg", "smpte170m", "bt2020nc")


class MediaError(RuntimeError):
    """ffmpeg or ffprobe failed, or a file is unusable. The message says why."""


def flags(text: str) -> list[str]:
    """Command-line options written as one string, for readability."""
    return text.split()


BT709_TAGS = flags(
    "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -color_range tv"
)


@dataclass(frozen=True)
class VideoInfo:
    """What the render and the proxy need to know about the first video stream."""

    width: int  # as displayed: rotation applied, pixel aspect ratio 1
    height: int
    fps: float
    duration: float
    start_time: float  # container start, where clip time 0 is
    rotation: int
    sar: float
    transfer: str
    matrix: str
    primaries: str
    has_audio: bool

    @property
    def hdr(self) -> bool:
        return self.transfer in HDR_TRANSFERS


def executable(binary: str) -> str:
    """The same ffmpeg the compressed copies are made with, and the ffprobe beside it."""
    ffmpeg = find_ffmpeg()
    if ffmpeg is None:
        return binary
    if binary == "ffmpeg":
        return ffmpeg
    beside = Path(ffmpeg).with_name(binary + Path(ffmpeg).suffix)
    return str(beside) if beside.is_file() else binary


def run(
    cmd: list[str], *, binary: str = "ffmpeg", loglevel: str = "error"
) -> subprocess.CompletedProcess:
    """Run ffmpeg/ffprobe without a shell; on failure raise with the useful stderr lines."""
    full = [executable(binary), "-hide_banner", "-loglevel", loglevel, *cmd]
    if binary == "ffmpeg":
        full[1:1] = ["-y", "-nostdin"]
    try:
        done = subprocess.run(full, capture_output=True, check=False)
    except FileNotFoundError as exc:
        raise MediaError(f"{binary} not found on PATH") from exc
    if done.returncode != 0:
        lines = [
            x for x in done.stderr.decode("utf-8", "replace").splitlines() if x.strip()
        ]
        raise MediaError(
            f"{binary} exited with {done.returncode}: " + " | ".join(lines[-12:])
        )
    return done


class EncodeError(MediaError):
    """The encoder failed, not the footage, so another encoder may still work."""


def _last_lines(log) -> str:
    log.seek(0)
    lines = log.read().decode("utf-8", "replace").splitlines()
    return " | ".join([x for x in lines if x.strip()][-12:])


def _command(cmd: list[str]) -> list[str]:
    return [executable("ffmpeg"), "-y", "-hide_banner", "-loglevel", "error", *cmd]


def decode_frames(cmd: list[str], width: int, height: int) -> Iterator[np.ndarray]:
    """Frames (BGR, writable) that ffmpeg writes to stdout as rawvideo, one at a time."""
    size = width * height * 3
    with tempfile.TemporaryFile() as log:  # a file can't fill up and block like a pipe
        process = subprocess.Popen(
            _command(["-nostdin", *cmd]), stdout=subprocess.PIPE, stderr=log
        )
        try:
            while len(data := process.stdout.read(size)) == size:
                yield np.frombuffer(bytearray(data), np.uint8).reshape(height, width, 3)
            if process.wait() != 0:
                raise MediaError(
                    f"ffmpeg exited with {process.returncode}: {_last_lines(log)}"
                )
        finally:  # also when the caller stops early
            process.kill()
            process.stdout.close()
            process.wait()


def encode_frames(frames: Iterable[np.ndarray], cmd: list[str]) -> None:
    """Feed frames to the stdin of an ffmpeg command; raise EncodeError if it fails."""
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(_command(cmd), stdin=subprocess.PIPE, stderr=log)
        try:
            for frame in frames:
                try:
                    process.stdin.write(frame.data)
                except OSError:  # ffmpeg is gone; its exit code and log say why
                    break
            try:
                process.stdin.close()
            except OSError:
                pass
            if process.wait() != 0:
                raise EncodeError(
                    f"ffmpeg exited with {process.returncode}: {_last_lines(log)}"
                )
        finally:
            process.kill()
            process.wait()


def probe(path: Path, count_packets: bool = False) -> dict:
    """ffprobe output (format and streams) as a dict; optionally with each stream's packet count."""
    if not Path(path).is_file():
        raise MediaError(f"file not found: {path}")
    extra = ["-count_packets"] if count_packets else []
    cmd = [*extra, *flags("-print_format json -show_format -show_streams"), str(path)]
    return json.loads(run(cmd, binary="ffprobe").stdout)


def _fraction(text: str | None, default: float) -> float:
    num, _, den = (text or "").replace(":", "/").partition("/")
    try:
        return float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return default


def _rotation(stream: dict) -> int:
    for side in stream.get("side_data_list", []):
        if "rotation" in side:
            return round(float(side["rotation"]))
    return round(float(stream.get("tags", {}).get("rotate", 0)))


def video_info(path: Path) -> VideoInfo:
    """Probe the first video stream; raise MediaError if there is none."""
    data = probe(path)
    streams = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None or not video.get("width"):
        raise MediaError(f"no video stream in {path}")
    sar = _fraction(video.get("sample_aspect_ratio"), 1.0) or 1.0
    width, height = round(int(video["width"]) * sar), int(video["height"])
    rotation = _rotation(video)
    if rotation % 180 != 0:
        width, height = height, width
    fmt = data.get("format", {})
    return VideoInfo(
        width=width,
        height=height,
        fps=_fraction(video.get("avg_frame_rate"), 0)
        or _fraction(video.get("r_frame_rate"), 0),
        duration=float(fmt.get("duration") or video.get("duration") or 0),
        start_time=float(fmt.get("start_time") or 0),
        rotation=rotation,
        sar=sar,
        transfer=video.get("color_transfer", ""),
        matrix=video.get("color_space", ""),
        primaries=video.get("color_primaries", ""),
        has_audio=any(s.get("codec_type") == "audio" for s in streams),
    )


def to_sdr_filter(info: VideoInfo, size: str) -> str:
    """Filters that scale to `size` ("W:H") and give SDR BT.709 yuv420p, whatever the source was.

    HDR is scaled first, in its own encoding, because tone mapping in float is slow at full size.
    """
    if info.hdr:
        tags = f"tin={info.transfer}:pin={info.primaries or 'bt2020'}:min={info.matrix or 'bt2020nc'}:rin=tv"
        chain = HDR_TO_SDR.replace("zscale=t=linear", f"zscale={tags}:t=linear", 1)
        return f"scale={size}:flags={SCALE_FLAGS},{chain}"
    # Phones tag BT.709; untagged HD is BT.709, untagged SD is BT.601.
    matrix = info.matrix if info.matrix in KNOWN_MATRICES else None
    matrix = matrix or ("bt709" if info.height >= 720 else "smpte170m")
    colors = f"in_color_matrix={matrix}:out_color_matrix=bt709:out_range=tv"
    return f"scale={size}:flags={SCALE_FLAGS}:{colors},format=yuv420p"


@cache
def has_nvenc() -> bool:
    """True if h264_nvenc can really encode here (a driver or GPU may be missing)."""
    try:
        run(
            flags("-f lavfi -i color=c=black:s=256x256:d=0.2 -c:v h264_nvenc -f null -")
        )
    except MediaError:
        return False
    return True


def make_proxy(original: Path, proxy: Path) -> None:
    """Write the compressed copy: H.264, 540 px short side, constant 30 fps, audio kept.

    Rotation is applied by ffmpeg; HDR is tone mapped. The proxy's clip time equals the
    original's: the first frame is held back to time 0 if the picture starts late.
    """
    info = video_info(original)
    short = f"min({PROXY_SHORT_SIDE},{'iw' if info.height > info.width else 'ih'})"
    size = f"'if(gt(iw,ih),-2,{short})':'if(gt(iw,ih),{short},-2)'"
    fix_sar = (
        "scale='trunc(iw*sar/2)*2':ih,setsar=1," if abs(info.sar - 1) > 1e-3 else ""
    )
    vf = f"{fix_sar}{to_sdr_filter(info, size)},fps={PROXY_FPS}:start_time=0"
    audio = (
        flags("-c:a aac -b:a 96k -af aresample=async=1:first_pts=0")
        if info.has_audio
        else ["-an"]
    )
    proxy = Path(proxy)
    proxy.parent.mkdir(parents=True, exist_ok=True)
    part = proxy.with_name(
        proxy.stem + ".part.mp4"
    )  # never leave a half-written proxy behind
    try:
        run(
            ["-i", str(original), *flags("-map 0:v:0 -map 0:a:0?"), "-vf", vf, *flags("-fps_mode passthrough"),
             *flags("-c:v libx264 -preset veryfast -crf 24 -pix_fmt yuv420p"), *BT709_TAGS, *audio,
             *flags("-movflags +faststart -f mp4"), str(part)]
        )  # fmt: skip
        part.replace(proxy)
    finally:
        part.unlink(missing_ok=True)


def read_frames(path: Path, fps: int = 10, long_side: int = 320) -> np.ndarray:
    """All frames of a file at `fps` as one uint8 array (frames, height, width, 3), BGR, scaled small.

    Frame k is the picture nearest to time k / fps.
    """
    info = video_info(path)
    factor = long_side / max(info.width, info.height)
    width, height = (
        max(2, round(v * factor / 2) * 2) for v in (info.width, info.height)
    )
    vf = f"fps={fps}:start_time=0,scale={width}:{height}:flags=area"
    out = run(
        ["-i", str(path), "-an", "-vf", vf, *flags("-pix_fmt bgr24 -f rawvideo -")]
    ).stdout
    count = len(out) // (width * height * 3)
    if count == 0:
        raise MediaError(f"no frames could be decoded from {path}")
    return np.frombuffer(out, np.uint8, count * width * height * 3).reshape(
        count, height, width, 3
    )
