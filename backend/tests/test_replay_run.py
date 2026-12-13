from pathlib import Path

import pytest
from test_replay_routes import HASHTAG, ByGroup, seed

from app import db
from app.replay import recognize, run, segments


def test_the_command_makes_the_lineup_and_publishes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    db.init(tmp_path / "app.db")
    seed(tmp_path)
    monkeypatch.setattr(recognize, "from_env", lambda: ByGroup())
    monkeypatch.setattr(segments, "snippet", lambda path, start, seconds=0: b"g1")

    code = run.main([HASHTAG, "--data-dir", str(tmp_path), "--skip-sync", "--publish"])

    out = capsys.readouterr().out
    assert code == 0
    assert "Band B - Two" in out and f"Published: /events/{HASHTAG}" in out
    with db.connect(tmp_path / "app.db") as conn:
        assert conn.execute("SELECT replay_published FROM events").fetchone()[0] == 1


def test_an_unknown_event_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    code = run.main(["Nope", "--data-dir", str(tmp_path)])

    assert code == 1
    assert "No event" in capsys.readouterr().err


def test_clips_can_be_hidden_from_the_replay_and_shown_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    db.init(tmp_path / "app.db")
    seed(tmp_path)
    monkeypatch.setattr(recognize, "from_env", lambda: ByGroup())
    monkeypatch.setattr(segments, "snippet", lambda path, start, seconds=0: b"g1")

    def hidden() -> list[int]:
        with db.connect(tmp_path / "app.db") as conn:
            return [
                r[0]
                for r in conn.execute("SELECT replay_hidden FROM clips ORDER BY id")
            ]

    run.main(
        [HASHTAG, "--data-dir", str(tmp_path), "--skip-sync", "--hide", "a1a1", "b2"]
    )
    assert hidden() == [1, 1, 0]
    assert "Hid 2 clip(s)" in capsys.readouterr().out

    run.main([HASHTAG, "--data-dir", str(tmp_path), "--skip-sync", "--unhide", "a1a1"])
    assert hidden() == [0, 1, 0]
