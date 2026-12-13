import os
import re
import shutil
import sqlite3
import struct
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.worker as worker_module
from app import compress
from app.worker import Worker
from tests.test_uploads import fake_mp4, send, start


def upload(client: TestClient, data: bytes | None = None) -> dict:
    data = data or fake_mp4(10)
    started = start(client, data).json()
    assert send(client, started, data, 0).json()["status"] == "uploaded"
    return started


def fake_ffmpeg(fail: set[str] = frozenset(), silent: bool = False):
    """Stands in for subprocess.run. Writes the output file unless told to fail."""
    calls, all_kwargs = [], []

    def run(cmd, **kwargs):
        calls.append(cmd)
        all_kwargs.append(kwargs)
        out = Path(cmd[-1])
        encoder = cmd[cmd.index("-c:v") + 1] if "-c:v" in cmd else "audio"
        if encoder in fail:
            return subprocess.CompletedProcess(cmd, 1, "", f"{encoder} broke\n")
        if encoder == "audio" and silent:
            return subprocess.CompletedProcess(
                cmd, 1, "", "Stream map '0:a:0' matches no streams.\n"
            )
        out.write_bytes(b"compressed " + encoder.encode())
        return subprocess.CompletedProcess(cmd, 0, "", "")

    run.calls, run.kwargs = calls, all_kwargs
    return run


def make_worker(client: TestClient, run, ffmpeg: str | None = "ffmpeg") -> Worker:
    state = client.app.state
    return Worker(state.db_path, state.storage, find_ffmpeg=lambda: ffmpeg, run=run)


def clip_row(client: TestClient, clip_id: str) -> sqlite3.Row:
    conn = sqlite3.connect(client.app.state.db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM clips WHERE id = ?", (clip_id,)).fetchone()
    conn.close()
    return row


def auth(started: dict) -> dict:
    return {"Authorization": f"Bearer {started['token']}"}


def test_compressed_copy_and_preview(client: TestClient) -> None:
    started = upload(client)
    run = fake_ffmpeg()
    assert make_worker(client, run).process_one() is True

    row = clip_row(client, started["clip_id"])
    assert row["status"] == "compressed"
    assert row["preview_key"].endswith("/preview.mp4")
    assert row["audio_key"].endswith("/audio.wav")

    # ffmpeg is shielded from Ctrl+C in the terminal.
    assert all(k in kwargs for kwargs in run.kwargs for k in compress.DETACHED)

    # The GPU encoder was tried first and worked.
    assert run.calls[0][run.calls[0].index("-c:v") + 1] == "h264_nvenc"

    url = f"/api/clips/{started['clip_id']}"
    status = client.get(f"{url}/upload", headers=auth(started)).json()
    assert status["status"] == "compressed"
    assert status["preview_bytes"] == len(b"compressed h264_nvenc")

    res = client.get(f"{url}/preview", headers=auth(started))
    assert res.status_code == 200
    assert res.headers["content-type"] == "video/mp4"
    assert client.get(f"{url}/preview").status_code == 404

    assert make_worker(client, run).process_one() is False  # Nothing left.


def test_two_workers_never_take_the_same_clip(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = upload(client)
    other, mine = fake_ffmpeg(), fake_ffmpeg()
    real_connect = worker_module.connect
    raced = False

    class RacingConnection:
        """Lets another worker take the clip just before this one tries to."""

        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def execute(self, sql: str, *args):
            nonlocal raced
            if "SET status = 'compressing'" in sql and not raced:
                raced = True
                make_worker(client, other).process_one()
            return self._conn.execute(sql, *args)

        def __getattr__(self, name: str):
            return getattr(self._conn, name)

    monkeypatch.setattr(
        worker_module, "connect", lambda path: RacingConnection(real_connect(path))
    )
    # This worker had already read the clip as waiting, but the other one took it.
    assert make_worker(client, mine).process_one() is True

    assert raced
    assert len(other.calls) == 2  # Video and audio, once.
    assert mine.calls == []
    assert clip_row(client, started["clip_id"])["status"] == "compressed"


def test_falls_back_to_cpu_encoder(client: TestClient) -> None:
    started = upload(client)
    make_worker(client, fake_ffmpeg(fail={"h264_nvenc"})).process_one()
    assert clip_row(client, started["clip_id"])["status"] == "compressed"


def test_failure_keeps_original(client: TestClient, tmp_path: Path) -> None:
    started = upload(client)
    make_worker(client, fake_ffmpeg(fail={"h264_nvenc", "libx264"})).process_one()

    row = clip_row(client, started["clip_id"])
    assert row["status"] == "failed"
    assert "libx264 broke" in row["failure_reason"]
    assert client.app.state.storage.path(row["storage_key"]).is_file()


def test_silent_clip_has_no_audio_file(client: TestClient) -> None:
    started = upload(client)
    make_worker(client, fake_ffmpeg(silent=True)).process_one()
    row = clip_row(client, started["clip_id"])
    assert (row["status"], row["audio_key"]) == ("compressed", None)


def test_waits_without_ffmpeg(client: TestClient) -> None:
    started = upload(client)
    assert make_worker(client, fake_ffmpeg(), ffmpeg=None).process_one() is False
    assert clip_row(client, started["clip_id"])["status"] == "uploaded"

    # The page is told, so it stops waiting. The test client has no ffmpeg.
    url = f"/api/clips/{started['clip_id']}/upload"
    assert client.get(url, headers=auth(started)).json()["can_compress"] is False


def test_ffmpeg_installed_while_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SETTOSOCIAL_FFMPEG", raising=False)
    monkeypatch.setattr(compress, "current_path", lambda: str(tmp_path))
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    assert compress.find_ffmpeg() is None

    exe = tmp_path / name  # "Installed" after the API started.
    exe.write_bytes(b"")
    exe.chmod(0o755)
    found = compress.find_ffmpeg()
    assert found is not None and Path(found) == exe  # Case-insensitive on Windows.


def test_restart_redoes_interrupted_clip(client: TestClient) -> None:
    started = upload(client)
    conn = sqlite3.connect(client.app.state.db_path)
    conn.execute("UPDATE clips SET status = 'compressing'")
    conn.commit()
    conn.close()

    worker = make_worker(client, fake_ffmpeg(), ffmpeg=None)
    worker.start()
    worker.stop()
    assert clip_row(client, started["clip_id"])["status"] == "uploaded"


REAL_FFMPEG = os.environ.get("SETTOSOCIAL_TEST_FFMPEG") or shutil.which("ffmpeg")


def bmp(w: int, h: int, shade: int) -> bytes:
    """A 24-bit BMP image: a gradient that moves with `shade`, so frames differ."""
    row = bytes((x + shade) % 256 for x in range(w) for _ in range(3))
    pixels = row * h  # Rows are a multiple of 4 bytes for these sizes, so no padding.
    header = struct.pack("<2sIHHI", b"BM", 54 + len(pixels), 0, 0, 54)
    info = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, len(pixels), 0, 0, 0, 0)
    return header + info + pixels


@pytest.mark.skipif(not REAL_FFMPEG, reason="needs ffmpeg (or SETTOSOCIAL_TEST_FFMPEG)")
def test_real_ffmpeg(tmp_path: Path) -> None:
    # A 6 s portrait video at 25 fps and a high bitrate, with a tone. The frames are
    # BMP images piped in, which even trimmed ffmpeg builds (like Remotion's) can read.
    w, h, fps, seconds = 360, 640, 25, 6
    frames = b"".join(bmp(w, h, shade=i * 3 % 256) for i in range(fps * seconds))
    original = tmp_path / "original.mp4"
    subprocess.run(
        [REAL_FFMPEG, "-hide_banner", "-y"]
        + ["-f", "image2pipe", "-c:v", "bmp", "-framerate", str(fps), "-i", "-"]
        + ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
        + ["-c:v", "libx264", "-preset", "ultrafast", "-b:v", "8M"]
        + ["-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(original)],
        input=frames,
        check=True,
        capture_output=True,
    )

    preview, audio = tmp_path / "preview.mp4", tmp_path / "audio.wav"
    assert compress.compress(REAL_FFMPEG, original, preview, audio) is True

    info = subprocess.run(
        [REAL_FFMPEG, "-hide_banner", "-i", str(preview)],
        check=False,  # ffmpeg exits 1 when given no output, but prints the info.
        capture_output=True,
        text=True,
    ).stderr
    assert re.search(r"Video: h264.*540x960.*30 fps", info), info
    assert "Audio: aac" in info
    assert preview.stat().st_size < original.stat().st_size
    assert audio.stat().st_size > 48000 * 2 * 5  # About 6 s of 16-bit mono.


def test_a_finished_clip_tells_the_replay_which_event_to_update(
    client: TestClient,
) -> None:
    upload(client)
    state = client.app.state
    told: list[int] = []
    worker = Worker(
        state.db_path,
        state.storage,
        find_ffmpeg=lambda: "ffmpeg",
        run=fake_ffmpeg(),
        on_clip_ready=told.append,
    )

    worker.process_one()

    assert told == [1]


def test_a_failure_in_that_callback_does_not_lose_the_clip(client: TestClient) -> None:
    started = upload(client)
    state = client.app.state

    def broken(event_id: int) -> None:
        raise RuntimeError("no")

    worker = Worker(
        state.db_path,
        state.storage,
        find_ffmpeg=lambda: "ffmpeg",
        run=fake_ffmpeg(),
        on_clip_ready=broken,
    )

    assert worker.process_one() is True
    assert clip_row(client, started["clip_id"])["status"] == "compressed"
