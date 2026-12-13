"""The template of a draft, saved by staff and used by the render."""

import json
from contextlib import closing

from fastapi.testclient import TestClient

from app import edit
from app.db import connect
from app.main import app
from app.pipeline.models import Candidate, Event, SyncedClip
from tests.test_selection import planned, review, url  # noqa: F401 - review is a fixture

STYLE = {
    "template": "headliner",
    "title": "Seara a doua",
    "intensity": 0.5,
    "look": "warm",
    "transitions": {"1": "dip"},
}


def test_a_draft_starts_classic_and_keeps_its_style(staff: TestClient, review) -> None:  # noqa: F811
    render_id, _ = review
    before = staff.get(url(render_id, "review")).json()
    assert before["style"]["template"] == "classic"
    assert {"classic", "pulse", "cinema"} <= {t["id"] for t in before["templates"]}
    assert before["suggestion"]["template"] in {t["id"] for t in before["templates"]}
    assert before["suggestion"]["reason"]
    assert staff.put(url(render_id, "style"), json=STYLE).status_code == 200
    after = staff.get(url(render_id, "review")).json()
    assert after["style"] == STYLE and after["slots"] == before["slots"]
    with closing(connect(app.state.db_path)) as conn:
        row = conn.execute(
            "SELECT * FROM renders WHERE id = ?", (render_id,)
        ).fetchone()
    assert row["touched"] == 1 and json.loads(row["plan"])["slots"] == 3


def test_bad_styles_are_refused(staff: TestClient, review) -> None:  # noqa: F811
    render_id, _ = review
    for bad in (
        {"template": "nope"},
        {"transitions": {"0": "dip"}},
        {"transitions": {"3": "dip"}},
        {"transitions": {"1": "spin"}},
        {"intensity": 9},
        {"title": "x" * 61},
    ):
        assert staff.put(url(render_id, "style"), json=bad).status_code == 422, bad
    assert staff.put(url(999, "style"), json=STYLE).status_code == 404
    assert staff.get(url(render_id, "review")).json()["style"]["template"] == "classic"


def test_the_render_gets_the_style_and_the_beats(tmp_path, monkeypatch) -> None:
    clips = [
        SyncedClip(
            id="c1", contributor="1", original="a", proxy="a", duration=60, offset=0
        )
    ]
    (tmp_path / "ref.wav").touch()
    event = Event(
        name="E", hashtag="e", reference_audio=tmp_path / "ref.wav", clips=clips
    )
    monkeypatch.setattr(edit, "_prepare", lambda *a, **k: (event, "c1", None))
    rendered = []
    monkeypatch.setattr(edit, "render", lambda e, plan, out: rendered.append(plan))
    plan = {"reference_clip": "c1", "moment": planned()["moment"]}
    picks = [Candidate(slot=0, clip_id="c1", contributor="1", start=0, end=18, score=1)]
    rows = [{"id": "c1", "person": 1}]

    def made(extra: dict) -> dict:
        return edit.render_chosen(
            {}, rows, None, tmp_path, lambda s: None, plan | extra, picks
        )

    assert made({})["template"] == "classic"  # a draft from before templates
    assert (
        made({"style": STYLE, "beats": [1.0], "drops": [2.0]})["template"]
        == "headliner"
    )
    assert rendered[1].style.title == "Seara a doua"
    assert (rendered[1].beats, rendered[1].drops) == ([1.0], [2.0])
