"""Edit templates: which effects go where. See docs/TRANSITIONS_PLAN.md.

A template is data. `Style` (models.py) names one and carries the small edits staff make on top;
`direct` turns both into frame numbers for the render.
"""

from bisect import bisect_right
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Literal

from app.pipeline.effects import (
    INTROS,
    SHAPE,
    Accent,
    Title,
    make_title,
    space_flashes,
)
from app.pipeline.models import (
    EditPlan,
    Look,
    Moment,
    Segment,
    Transition,
    TransitionKind,
)

FPS = 30
CROSSFADE_S = 0.4
MAX_SHARE = 0.5  # of the shorter neighboring segment, as in the planner
PULSE_GAP = 10  # frames: on faster beats only every other one gets a pulse
TITLE_FADE = 6  # frames
TITLE_MIN_S, TITLE_MAX_S = 1.5, 3.0  # how long a title on the first shot stays
LONG_SHOT_S = 1.5  # an average shot from here on has beats to pulse on
BLACK_AND_WHITE_S = 3.0  # at most this long before the drop


@dataclass(frozen=True)
class Template:
    name: str
    description: str
    # None keeps the planner's own transitions
    cuts: tuple[TransitionKind, ...] | None = ("cut",)
    drop: TransitionKind = "cut"
    pulse: TransitionKind | None = None  # on every beat between the cuts
    # cuts and pulses from the drop on, if different
    cuts_after: tuple[TransitionKind, ...] | None = None
    pulse_after: TransitionKind | None = None
    beats_per_cut: int | None = None  # None: the planner decides
    intro: str | None = None
    look: Look = "none"
    cinema: bool = False  # a wide window on black instead of the full frame
    mono_before_drop: bool = False
    title: Literal["first", "always"] = "first"
    title_size: int = 120
    title_y: float = 0.5
    title_default: bool = True  # the event's name if staff wrote nothing

    def __post_init__(self) -> None:
        assert self.intro is None or self.intro in INTROS


TEMPLATES: dict[str, Template] = {
    "classic": Template(
        name="Classic",
        description="Hard cuts on the beat, one effect on the drop.",
        cuts=None,
        title_default=False,
    ),
    "quick_cuts": Template(
        name="Quick cuts",
        description="Fast hard cuts and a small title all the way through.",
        beats_per_cut=2,
        title="always",
        title_size=52,
    ),
    "moments": Template(
        name="Moments",
        description="Calm hard cuts, with a large title on the first shot.",
        beats_per_cut=4,
        look="vivid",
    ),
    "pulse": Template(
        name="Pulse",
        description="Comes into focus, then blurs on every beat and burns white after the drop.",
        cuts=("smear",),
        pulse="smear",
        drop="burn",
        cuts_after=("burn",),
        pulse_after="burn",
        beats_per_cut=8,
        intro="focus",
        look="vivid",
        title_default=False,
    ),
    "headliner": Template(
        name="Headliner",
        description="Shutter opening with a title, then whips and zooms in turn.",
        cuts=("whip", "zoom"),
        drop="flash",
        beats_per_cut=4,
        intro="shutter",
        look="vivid",
    ),
    "cinema": Template(
        name="Cinema",
        description="Wide window on black with a line of text. Black and white up to the drop.",
        cuts=("cut", "cut", "cut", "whip"),
        drop="invert",
        beats_per_cut=2,
        look="warm",
        cinema=True,
        mono_before_drop=True,
        title="always",
        title_size=48,
        title_y=0.275,
    ),
}


def suggest(
    moment: Moment, slots: int, beats: list[float], drops: list[float]
) -> tuple[str, str]:
    """The template that suits a draft, and why. Rules of thumb on the music and the pace."""
    if moment.mood == "calm":
        return "moments", "The music is calm, so plain cuts and a title fit best."
    shot = (moment.end - moment.start) / max(slots, 1)
    if drops:
        build_up = min(drops) - moment.start
        if beats and shot >= LONG_SHOT_S:
            return (
                "pulse",
                f"It drops {build_up:.0f} s in, and the shots are long enough to pulse.",
            )
        if build_up >= BLACK_AND_WHITE_S:
            return "cinema", f"There are {build_up:.0f} s to build up before the drop."
    elif shot < LONG_SHOT_S:
        return (
            "quick_cuts",
            "The cuts are fast already and there is no drop to build to.",
        )
    return "headliner", "The music is energetic, so whips and zooms keep it moving."


@dataclass
class Direction:
    """Everything the compositor needs besides the segments, in output frames."""

    accents: list[Accent]
    intensity: float
    look: Look
    cinema: bool
    intro: str | None
    mono: range = field(default_factory=lambda: range(0))
    title: Title | None = None
    title_until: int | None = None  # None: stays to the end

    def accent_at(self, frame: int) -> Accent | None:
        """The strongest effect on this frame."""
        active = [a for a in self.accents if a.strength(frame) > 0]
        return max(active, key=lambda a: a.strength(frame), default=None)

    def title_opacity(self, frame: int) -> float:
        if self.title_until is None:
            return 1.0
        return max(0.0, min(1.0, (self.title_until - frame) / TITLE_FADE))


def template_of(plan: EditPlan) -> Template:
    try:
        return TEMPLATES[plan.style.template]
    except KeyError:
        raise ValueError(f"unknown template {plan.style.template!r}") from None


def _is_drop(plan: EditPlan, segment: Segment) -> bool:
    drops = plan.drops or ([plan.moment.drop] if plan.moment.drop is not None else [])
    return any(abs(segment.start - d) < 0.5 / FPS for d in drops)


def _turn(plan: EditPlan) -> float:
    """When the second, stronger half of a template starts: the first drop, else a third in."""
    drops = plan.drops or ([plan.moment.drop] if plan.moment.drop is not None else [])
    start, end = plan.moment.start, plan.moment.end
    return min(drops, default=start + (end - start) / 3)


def transitions(plan: EditPlan) -> list[Transition]:
    """How each segment begins, with the template and staff's own choices applied."""
    template, style = template_of(plan), plan.style
    turn = _turn(plan)
    out = [Transition()]
    for i, (before, segment) in enumerate(pairwise(plan.segments), 1):
        chosen = (
            style.transitions.get(segment.slot) if segment.slot is not None else None
        )
        if chosen is None and template.cuts is None:
            out.append(segment.transition)
            continue
        if chosen is not None:
            kind = chosen
        elif _is_drop(plan, segment):
            kind = template.drop
        else:
            late = segment.start >= turn and template.cuts_after
            cuts = template.cuts_after if late else template.cuts
            kind = cuts[(i - 1) % len(cuts)]
        if kind == "cut":
            out.append(Transition())
            continue
        wanted = CROSSFADE_S if kind == "crossfade" else sum(SHAPE[kind]) / FPS
        shortest = min(before.end - before.start, segment.end - segment.start)
        out.append(Transition(kind=kind, duration=min(wanted, MAX_SHARE * shortest)))
    return out


def accent_for(frame: int, transition: Transition) -> Accent | None:
    """The effect of a transition on the cut at `frame`, if it is one that needs no overlap."""
    if transition.kind in ("cut", "crossfade"):
        return None
    before, after = SHAPE[transition.kind]
    if transition.kind != "invert":  # a negative stays as short as it is
        total = max(2, round(transition.duration * FPS))
        before = max(1, round(total * before / (before + after)))
        after = max(1, total - before)
    return Accent(frame, transition.kind, before, after)


def _pulses(plan: EditPlan, template: Template, cuts: list[int]) -> list[Accent]:
    """An accent on every beat that isn't a cut."""
    if template.pulse is None:
        return []
    start, turn = plan.moment.start, _turn(plan)
    out = []
    last = -PULSE_GAP
    for beat in plan.beats:
        frame = round((beat - start) * FPS)
        if frame <= 0 or frame >= cuts[-1]:
            continue
        # Cuts have their own effect, so a pulse keeps its distance from them too.
        k = bisect_right(cuts, frame)
        if frame - max(last, cuts[k - 1]) < PULSE_GAP or cuts[k] - frame < PULSE_GAP:
            continue
        last = frame
        kind = template.pulse
        if beat >= turn and template.pulse_after:
            kind = template.pulse_after
        out.append(Accent(frame, kind, *SHAPE[kind], on_cut=False))
    return out


def _mono(plan: EditPlan, template: Template) -> range:
    """Frames shown in black and white: whole segments leading up to the first drop."""
    drops = plan.drops or ([plan.moment.drop] if plan.moment.drop is not None else [])
    if not template.mono_before_drop or not drops:
        return range(0)
    drop, start = min(drops), plan.moment.start
    starts = [
        s.start for s in plan.segments if drop - BLACK_AND_WHITE_S <= s.start < drop
    ]
    if not starts:
        return range(0)
    return range(round((starts[0] - start) * FPS), round((drop - start) * FPS))


def direct(plan: EditPlan, event_name: str, width: int, height: int) -> Direction:
    """Frame-exact directions for a plan whose segments have their final transitions."""
    template, style = template_of(plan), plan.style
    start = plan.moment.start
    total = round((plan.moment.end - start) * FPS)
    cuts = [round((s.start - start) * FPS) for s in plan.segments]
    accents = [
        a
        for cut, s in zip(cuts[1:], plan.segments[1:], strict=True)
        if (a := accent_for(cut, s.transition))
    ]
    accents += _pulses(plan, template, [*cuts, total])

    text = style.title
    if text is None:
        text = event_name if template.title_default else ""
    title = make_title(
        text,
        template.title_size,
        800 if template.title_size > 60 else 600,
        template.title_y,
        width,
        height,
    )
    until = None
    if template.title == "first":
        first_shot = plan.segments[0].end - start
        until = round(min(max(first_shot, TITLE_MIN_S), TITLE_MAX_S) * FPS)
    return Direction(
        accents=space_flashes(accents),
        intensity=style.intensity,
        look=style.look or template.look,
        cinema=template.cinema,
        intro=template.intro if style.intensity > 0 else None,
        mono=_mono(plan, template),
        title=title,
        title_until=until,
    )
