import subprocess
from pathlib import Path

import pytest
from synth import SR, make_reference, phone_copy, write_wav

from app import db, edit
from app.compress import find_ffmpeg
from app.storage import LocalStorage
from app.sync.report import reference_file

pytestmark = pytest.mark.skipif(find_ffmpeg() is None, reason="no ffmpeg")

FRAME_S = 1 / 30
EVENT = 1


def make_mp4(path: Path, samples) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    wav = path.with_suffix(".wav")
    write_wav(wav, samples)
    subprocess.run(
        [
            str(find_ffmpeg()), "-y", "-v", "error",
            "-f", "lavfi", "-i", f"color=c=black:s=64x64:d={len(samples) / SR}:r=30",
            "-i", str(wav), "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path),
        ],
        check=True,
    )  # fmt: skip


def add_clip(root: Path, cid: str, person: int, samples) -> None:
    storage_key = f"{EVENT}/{cid}/original.mp4"
    make_mp4(root / "uploads" / storage_key, samples)
    conn = db.connect(root / "app.db")
    conn.execute(
        "INSERT OR IGNORE INTO contributors (id, event_id, device_id, created_at)"
        " VALUES (?, ?, ?, 'now')",
        (person, EVENT, f"d{person}"),
    )
    conn.execute(
        "INSERT INTO clips (id, contributor_id, original_name, size_bytes, storage_key,"
        " status, token_hash, preview_key, audio_key, duration_s, created_at, updated_at)"
        " VALUES (?, ?, 'x.mp4', 1, ?, 'compressed', 'h', ?, ?, ?, 'now', 'now')",
        (cid, person, storage_key, storage_key, storage_key, len(samples) / SR),
    )
    conn.commit()
    conn.close()


def prepare(root: Path, monkeypatch, reference_id=None, local=False):
    monkeypatch.setenv("SETTOSOCIAL_DATA_DIR", str(root))
    conn = db.connect(root / "app.db")
    event = conn.execute("SELECT * FROM events WHERE id = ?", (EVENT,)).fetchone()
    rows = edit.ready_clips(conn, EVENT)
    result = edit._prepare(
        event, rows, LocalStorage(root / "uploads"), root / "work", lambda _: None,
        reference_id, local=local,
    )  # fmt: skip
    conn.close()
    return result


def test_clips_are_placed_and_staffs_nudge_is_applied(
    tmp_path: Path, monkeypatch
) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(120)
    long_id, short_id = "a1" * 16, "b2" * 16
    add_clip(tmp_path, long_id, 1, phone_copy(night, 0, 60, seed=1, snr_db=10))
    add_clip(tmp_path, short_id, 2, phone_copy(night, 30, 20, seed=2, snr_db=10))
    conn = db.connect(tmp_path / "app.db")
    conn.execute(
        "INSERT INTO clip_nudges (clip_id, nudge_ms, updated_at) VALUES (?, 90, 'now')",
        (short_id,),
    )
    conn.commit()
    conn.close()

    event, music, _ = prepare(tmp_path, monkeypatch)

    clips = {c.id: c for c in event.clips}
    assert music == long_id  # no soundboard: the longest clip is the music
    assert clips[short_id].offset == pytest.approx(30, abs=FRAME_S)
    assert clips[short_id].nudge == pytest.approx(0.09)
    assert clips[long_id].nudge == 0.0


def test_the_soundboard_recording_is_the_music_when_there_is_one(
    tmp_path: Path, monkeypatch
) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(120)
    first, second = "a1" * 16, "b2" * 16
    add_clip(tmp_path, first, 1, phone_copy(night, 20, 30, seed=1, snr_db=10))
    add_clip(tmp_path, second, 2, phone_copy(night, 70, 30, seed=2, snr_db=10))
    board = reference_file(tmp_path, EVENT)
    board.parent.mkdir(parents=True)
    write_wav(board, night)

    event, music, _ = prepare(tmp_path, monkeypatch)
    again, music_again, _ = prepare(tmp_path, monkeypatch, edit.SOUNDBOARD)

    offsets = {c.id: c.offset for c in event.clips}
    assert music == music_again == edit.SOUNDBOARD
    assert offsets[first] == pytest.approx(20, abs=FRAME_S)
    assert offsets[second] == pytest.approx(70, abs=FRAME_S)
    assert [c.offset for c in again.clips] == [offsets[first], offsets[second]]


def test_a_plan_made_on_the_soundboard_needs_it_to_render(
    tmp_path: Path, monkeypatch
) -> None:
    db.init(tmp_path / "app.db")
    add_clip(tmp_path, "a1" * 16, 1, make_reference(30))

    with pytest.raises(edit.CannotMakeVideo, match="soundboard"):
        prepare(tmp_path, monkeypatch, edit.SOUNDBOARD)


def test_clips_marked_synced_or_unsynced_are_still_used_for_videos(
    tmp_path: Path,
) -> None:
    db.init(tmp_path / "app.db")
    add_clip(tmp_path, "a1" * 16, 1, make_reference(30))
    add_clip(tmp_path, "b2" * 16, 2, make_reference(30, seed=2))
    add_clip(tmp_path, "c3" * 16, 3, make_reference(30, seed=3))
    conn = db.connect(tmp_path / "app.db")
    conn.execute("UPDATE clips SET status = 'synced' WHERE id = ?", ("b2" * 16,))
    conn.execute("UPDATE clips SET status = 'unsynced' WHERE id = ?", ("c3" * 16,))
    conn.commit()

    ids = {r["id"] for r in edit.ready_clips(conn, EVENT)}
    conn.close()

    assert ids == {"a1" * 16, "b2" * 16, "c3" * 16}


def test_locally_each_clip_is_a_camera_in_the_pipeline_too(
    tmp_path: Path, monkeypatch
) -> None:
    db.init(tmp_path / "app.db")
    night = make_reference(60)
    add_clip(tmp_path, "a1" * 16, 1, phone_copy(night, 0, 40, seed=1, snr_db=10))
    add_clip(tmp_path, "b2" * 16, 1, phone_copy(night, 10, 30, seed=2, snr_db=10))

    event, _, _ = prepare(tmp_path, monkeypatch)
    locally, _, _ = prepare(tmp_path, monkeypatch, local=True)

    assert len({c.contributor for c in event.clips}) == 1
    assert len({c.contributor for c in locally.clips}) == 2
