import json
from contextlib import closing
from pathlib import Path

import pytest
from test_replay_routes import CLIPS, seed

from app import db
from app.replay import segments
from app.replay.build import build_replay
from app.replay.recognize import Match
from app.sync.report import result_path


class Counting:
    """Recognizer that counts how often it is asked."""

    def __init__(self) -> None:
        self.asked = 0

    def recognize(self, wav: bytes) -> Match | None:
        self.asked += 1
        return Match("Band A", "One") if wav == b"g0" else Match("Band B", "Two")


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db.init(tmp_path / "app.db")
    seed(tmp_path)
    monkeypatch.setattr(
        segments,
        "snippet",
        lambda path, start, seconds=0: b"g1" if "c3" in str(path) else b"g0",
    )
    return tmp_path


def songs(root: Path) -> list[tuple]:
    with closing(db.connect(root / "app.db")) as conn:
        return [
            tuple(r)
            for r in conn.execute(
                "SELECT group_id, artist, title, source FROM segments ORDER BY group_id"
            )
        ]


def edit_report(root: Path, change) -> None:
    path = result_path(root, 1)
    report = json.loads(path.read_text(encoding="utf-8"))
    change(report)
    path.write_text(json.dumps(report), encoding="utf-8")


def test_footage_that_already_has_songs_is_not_asked_about_again(root: Path) -> None:
    asked = Counting()
    build_replay(root, 1, asked)
    first = asked.asked

    build_replay(root, 1, asked)

    assert first > 0
    assert asked.asked == first
    assert [s[2] for s in songs(root)] == ["One", "Two"]


def test_songs_follow_their_footage_when_sync_numbers_the_groups_differently(
    root: Path,
) -> None:
    asked = Counting()
    build_replay(root, 1, asked)
    with closing(db.connect(root / "app.db")) as conn:
        conn.execute(
            "UPDATE segments SET source = 'staff', title = 'Mine' WHERE group_id = 0"
        )
        conn.commit()

    def renumber(report: dict) -> None:
        for g in report["groups"]:
            g["id"] += 5

    edit_report(root, renumber)
    before = asked.asked
    build_replay(root, 1, asked)

    assert asked.asked == before
    by_group = {s[0]: s for s in songs(root)}
    assert set(by_group) == {5, 6}
    assert by_group[5][2] == "Mine" and by_group[5][3] == "staff"


def test_only_a_group_whose_clips_changed_is_asked_again(root: Path) -> None:
    asked = Counting()
    build_replay(root, 1, asked)
    before = asked.asked

    def drop_a_camera(report: dict) -> None:
        report["groups"][0]["clips"].pop()  # group 0 loses a camera

    edit_report(root, drop_a_camera)
    build_replay(root, 1, asked)

    # Group 0 was asked about again; group 1 (one clip, one lookup) was not.
    assert 0 < asked.asked - before < before


def test_a_clip_staff_hid_is_out_of_the_lineup(root: Path) -> None:
    asked = Counting()
    build_replay(root, 1, asked)
    with closing(db.connect(root / "app.db")) as conn:
        conn.execute("UPDATE clips SET replay_hidden = 1 WHERE id = ?", (CLIPS[2],))
        conn.commit()

    build_replay(root, 1, asked)

    assert [s[1:3] for s in songs(root)] == [("Band A", "One")]
