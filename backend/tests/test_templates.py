from itertools import pairwise
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.pipeline.models import Style
from app.pipeline.planner import build_plan
from app.pipeline.run import style_from
from app.pipeline.templates import TEMPLATES, direct, suggest, transitions
from tests.builders import make_analysis, make_clip, make_event, make_music
from tests.test_planner import moment


def planned(template="classic", drop=8.0, **style):
    clips = [make_clip(f"c{i}", f"p{i}", 0, 60) for i in range(5)]
    plan = build_plan(
        make_event(clips),
        make_music(drops=[int(drop // 2)] if drop else [], energy=0.3),
        {c.id: make_analysis(c) for c in clips},
        moment(start=0.0, end=20.0, drop=drop),
        beats_per_cut=TEMPLATES[template].beats_per_cut,
    )
    plan.style = Style(template=template, **style)
    for segment, transition in zip(plan.segments, transitions(plan), strict=True):
        segment.transition = transition
    return plan


def directed(plan):
    return direct(plan, "Untold", 1080, 1920)


def test_classic_keeps_the_planners_transitions() -> None:
    plan = planned()
    kinds = {s.start: s.transition.kind for s in plan.segments}
    assert kinds.pop(8.0) == "flash" and set(kinds.values()) == {"cut"}
    assert directed(plan).title is None


@pytest.mark.parametrize("template", TEMPLATES)
def test_the_drop_is_a_cut_and_transitions_fit(template) -> None:
    plan = planned(template)
    assert 8.0 in [s.start for s in plan.segments]
    assert plan.segments[0].transition.kind == "cut"
    for a, b in pairwise(plan.segments):
        assert b.transition.duration <= 0.5 * min(a.end - a.start, b.end - b.start)
    pace = TEMPLATES[template].beats_per_cut
    if pace:
        assert max(s.end - s.start for s in plan.segments) <= pace * 0.5 + 1e-6


def test_pulse_hits_every_beat_and_burns_only_from_the_drop() -> None:
    accents = directed(planned("pulse")).accents
    assert [a.frame for a in accents] == list(range(15, 600, 15))
    assert {a.kind for a in accents if a.frame < 240} == {"smear"}
    assert {a.kind for a in accents if a.frame >= 240} == {"burn"}


def test_pulse_skips_beats_that_are_too_fast() -> None:
    plan = planned("pulse")
    plan.beats = [k * 0.25 for k in range(81)]
    frames = [a.frame for a in directed(plan).accents]
    assert min(b - a for a, b in pairwise(frames)) >= 10


def test_cinema_is_black_and_white_up_to_the_drop() -> None:
    direction = directed(planned("cinema"))
    assert direction.mono.stop == 240 and 0 < len(direction.mono) <= 90
    assert directed(planned("cinema", drop=None)).mono == range(0)


def test_staffs_edits_win_over_the_template() -> None:
    slot = 3
    plan = planned("headliner", transitions={slot: "dip"}, title="Seara 2", look="mono")
    assert next(s for s in plan.segments if s.slot == slot).transition.kind == "dip"
    direction = directed(plan)
    assert direction.look == "mono" and direction.title is not None
    assert directed(planned("headliner", title="")).title is None


def test_a_plan_saved_before_templates_still_works() -> None:
    plan = planned()
    old = plan.model_dump(exclude={"beats", "drops", "style"})
    plan = type(plan).model_validate(old)
    assert directed(plan).accents


def test_an_unknown_template_is_an_error() -> None:
    plan = planned()
    plan.style = Style(template="nope")
    with pytest.raises(ValueError, match="unknown template"):
        transitions(plan)


@pytest.mark.parametrize(
    "mood, slots, drops, expected",
    [
        ("calm", 5, [8.0], "moments"),
        ("energetic", 10, [8.0], "pulse"),
        ("energetic", 20, [8.0], "cinema"),
        ("energetic", 20, [1.0], "headliner"),
        ("energetic", 20, [], "quick_cuts"),
        ("energetic", 10, [], "headliner"),
    ],
)
def test_suggestions(mood, slots, drops, expected) -> None:
    template, reason = suggest(
        moment(mood, start=0.0, end=20.0), slots, [0.0, 0.5], drops
    )
    assert template == expected and template in TEMPLATES and reason


def options(**given):
    names = ("template", "title", "intensity", "look", "transition")
    return SimpleNamespace(**{n: given.get(n) for n in names})


def test_command_line_edits_add_to_the_saved_style() -> None:
    saved = Style(template="pulse", title="A", transitions={4: "whip"})
    style = style_from(options(title="B", transition=["2=dip"]), saved)
    assert style == Style(
        template="pulse", title="B", transitions={4: "whip", 1: "dip"}
    )
    for bad in (["1=dip"], ["dip"], ["2=spin"]):
        with pytest.raises((ValueError, ValidationError)):
            style_from(options(transition=bad), saved)
