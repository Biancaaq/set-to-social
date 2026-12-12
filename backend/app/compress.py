"""The compressed copy every upload gets for analysis (spec II).

The copy is H.264 at 540 px on the short side, a constant 30 fps and a low bitrate,
and the audio is also saved on its own as 48 kHz mono WAV. The HD original is never
changed. ffmpeg turns the picture upright from the phone's rotation flag by default.
"""

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

Runner = Callable[..., subprocess.CompletedProcess]

# The NVIDIA encoder first, the CPU encoder if that fails (no GPU, or a busy one).
# Both aim for about 900 kbit/s and never more than 1.2 Mbit/s.
VIDEO_ENCODERS = [
    [
        "-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "28",
        "-b:v", "900k", "-maxrate", "1200k", "-bufsize", "2400k",
    ],
    [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-maxrate", "1200k", "-bufsize", "2400k",
    ],
]  # fmt: skip

# 540 px on the short side, whichever way round the video is. -2 keeps the other side
# even, which H.264 needs.
SCALE = "scale=w='if(gt(iw,ih),-2,540)':h='if(gt(iw,ih),540,-2)',format=yuv420p"

TIMEOUT_SECONDS = 30 * 60

# ffmpeg runs in its own process group, so a Ctrl+C in the terminal, or the dev server
# restarting after a code change, doesn't stop it halfway. If the API does stop, the
# clip is still "compressing" and is done again when it starts.
DETACHED = (
    {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    if sys.platform == "win32"
    else {"start_new_session": True}
)


class CompressError(RuntimeError):
    pass


def find_ffmpeg() -> str | None:
    """SETTOSOCIAL_FFMPEG if it points to a file, else ffmpeg on the PATH.

    Called each time it's needed, with the PATH as it is now, so installing ffmpeg
    while the API runs is enough: no restart.
    """
    configured = os.environ.get("SETTOSOCIAL_FFMPEG")
    if configured:
        return configured if Path(configured).is_file() else None
    return shutil.which("ffmpeg", path=current_path())


def current_path() -> str:
    """This process's PATH, plus on Windows the PATH saved in the registry now.

    A program keeps the PATH it started with, so it misses anything installed later.
    Windows keeps the up-to-date value in the registry, where new terminals read it.
    """
    parts = [os.environ.get("PATH", "")]
    if sys.platform == "win32":
        import winreg

        keys = [
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
            ),
            (winreg.HKEY_CURRENT_USER, "Environment"),
        ]
        for root, key in keys:
            try:
                with winreg.OpenKey(root, key) as k:
                    value, _ = winreg.QueryValueEx(k, "Path")
            except OSError:
                continue
            parts.append(os.path.expandvars(value))
    return os.pathsep.join(parts)


def compress(
    ffmpeg: str,
    original: Path,
    preview: Path,
    audio: Path,
    run: Runner = subprocess.run,
) -> bool:
    """Writes the compressed copy and the audio. Returns False if the clip has no sound."""
    base = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(original)]

    errors = []
    for encoder in VIDEO_ENCODERS:
        result = run(
            [
                *base,
                # A constant 30 fps. Frames are repeated or dropped, never retimed, so
                # time t in the copy is time t in the original (spec II-3). The fps
                # filter is explicit because "-r 30 -fps_mode cfr" alone shifted the
                # picture of a variable frame rate phone clip by two frames.
                *["-map", "0:v:0", "-map", "0:a:0?", "-vf", f"fps=30,{SCALE}"],
                *["-r", "30", "-fps_mode", "cfr"],
                *encoder,
                *["-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart"],
                str(preview),
            ],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            **DETACHED,
        )
        if result.returncode == 0:
            break
        errors.append(_last_line(result.stderr))
    else:
        preview.unlink(missing_ok=True)
        raise CompressError(errors[-1])

    result = run(
        [*base, "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "48000"]
        + ["-c:a", "pcm_s16le", str(audio)],
        capture_output=True,
        text=True,
        timeout=TIMEOUT_SECONDS,
        **DETACHED,
    )
    if result.returncode == 0:
        return True
    audio.unlink(missing_ok=True)
    if "matches no streams" in result.stderr:
        return False  # A silent clip. Sync will leave it unsynced, not fail it.
    raise CompressError(_last_line(result.stderr))


def _last_line(stderr: str) -> str:
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return lines[-1] if lines else "ffmpeg failed without saying why"
