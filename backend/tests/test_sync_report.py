from contextlib import closing
from pathlib import Path

import pytest
from synth import SR, make_reference, phone_copy, write_wav

from app import db
from app.compress import find_ffmpeg
from app.pipeline.run import load_event
from app.sync.export import export_event
from app.sync.report import reference_file, run_event_sync

pytestmark = pytest.mark.skipif(find_ffmpeg() is None, reason="no ffmpeg")

FRAME_S = 1 / 30


def add_clip(root: Path, cid: str, samples) -> None:
    """A compressed clip in the database, with its audio file."""
    audio = root / "uploads" / "1" / cid / "audio.wav"
    audio.parent.mkdir(parents=True)
    write_wav(audio, samples)
    conn = db.connect(root / "app.db")
    conn.execute(
        "INSERT OR IGNORE INTO contributors (id, event_id, device_id, created_at)"
        " VALUES (1, 1, 'd', 'now')"
    )
    conn.execute(
        "INSERT INTO clips (id, contributor_id, original_name, size_bytes, storage_key,"
        " status, token_hash, preview_key, audio_key, duration_s, created_at, updated_at)"
        " VALUES (?, 1, ?, 1, ?, 'compressed', 'h', ?, ?, ?, 'now', 'now')",
        (
            cid,
            f"{cid[:4]}.mp4",
            f"1/{cid}/original.mp4",
            f"1/{cid}/preview.mp4",
            f"1/{cid}/audio.wav",
            len(samples) / SR,
        ),
    )
    conn.commit()
    conn.close()


def test_clips_are_matched_to_the_soundboard_recording(tmp_path: Path) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(150)
    recording = reference_file(tmp_path, 1)
    recording.parent.mkdir(parents=True)
    write_wav(recording, night)  # ffmpeg reads the content, not the ".audio" name
    first, second = "a1" * 16, "b2" * 16
    stranger = "c3" * 16
    add_clip(tmp_path, first, phone_copy(night, 20, 30, seed=1, snr_db=10))
    add_clip(tmp_path, second, phone_copy(night, 90, 30, seed=2, snr_db=10))
    add_clip(
        tmp_path, stranger, phone_copy(make_reference(60, seed=9), 5, 30, snr_db=10)
    )
    progress: list[tuple[int, int]] = []

    report = run_event_sync(
        tmp_path, 1, lambda done, total: progress.append((done, total))
    )

    assert report["mode"] == "soundboard"
    group = report["groups"][0]
    assert group["reference"] is None  # the recording is not one of the clips
    placed = {c["id"]: c for c in group["clips"]}
    assert placed[first]["offset"] == pytest.approx(20, abs=FRAME_S)
    assert placed[second]["offset"] == pytest.approx(90, abs=FRAME_S)
    assert group["origin"] == pytest.approx(20, abs=FRAME_S)
    assert [u["id"] for u in report["unsynced"]] == [stranger]
    assert report["unsynced"][0]["reason"]
    assert progress[-1] == (3, 3)
    with closing(db.connect(tmp_path / "app.db")) as conn:
        status = {
            r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM clips")
        }
    assert status == {first: "synced", second: "synced", stranger: "unsynced"}


def test_sync_can_be_limited_to_some_clips(tmp_path: Path) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(150)
    first, second, left_out = "a1" * 16, "b2" * 16, "c3" * 16
    add_clip(tmp_path, first, phone_copy(night, 20, 40, seed=1, snr_db=10))
    add_clip(tmp_path, second, phone_copy(night, 35, 40, seed=2, snr_db=10))
    add_clip(tmp_path, left_out, phone_copy(night, 50, 40, seed=3, snr_db=10))

    report = run_event_sync(tmp_path, 1, only={first, second})

    in_report = {c["id"] for g in report["groups"] for c in g["clips"]}
    in_report |= {u["id"] for u in report["unsynced"]}
    assert in_report == {first, second}
    with closing(db.connect(tmp_path / "app.db")) as conn:
        status = conn.execute(
            "SELECT status FROM clips WHERE id = ?", (left_out,)
        ).fetchone()[0]
    assert status == "compressed"  # untouched


def test_export_of_a_soundboard_sync_keeps_the_recordings_timeline(
    tmp_path: Path,
) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(150)
    recording = reference_file(tmp_path, 1)
    recording.parent.mkdir(parents=True)
    write_wav(recording, night)
    first, second = "a1" * 16, "b2" * 16
    add_clip(tmp_path, first, phone_copy(night, 20, 30, seed=1, snr_db=10))
    add_clip(tmp_path, second, phone_copy(night, 90, 30, seed=2, snr_db=10))
    run_event_sync(tmp_path, 1)

    event = load_event(export_event(tmp_path, 1, 0))

    offsets = {c.id: c.offset for c in event.clips}
    assert offsets[first] == pytest.approx(20, abs=FRAME_S)  # not moved to start at 0
    assert offsets[second] == pytest.approx(90, abs=FRAME_S)
    assert event.reference_audio.resolve() == recording.resolve()
