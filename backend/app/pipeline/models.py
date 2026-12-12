"""Data passed between the pipeline steps. See docs/EDIT_PIPELINE.md.

Two clocks, both in seconds (never frame numbers, phones record variable frame rates):
- timeline time: position in the reference audio
- clip time: position in one clip, the same in the HD original and the compressed copy
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

Mood = Literal["energetic", "calm"]
TransitionKind = Literal[
    "cut", "crossfade", "flash", "zoom", "whip", "smear", "burn", "invert", "dip"
]
Look = Literal["none", "vivid", "mono", "warm"]


class SyncedClip(BaseModel):
    """What sync hands over for one clip."""

    id: str
    contributor: str
    handle: str | None = None
    original: Path
    proxy: Path
    duration: float
    offset: float = Field(description="timeline time at which the clip starts")
    rate: float = Field(
        1.0, description="timeline seconds per clip second (recorder drift)"
    )
    nudge: float = Field(
        0.0, description="staff correction in seconds, added to offset"
    )
    confidence: float = Field(1.0, ge=0, le=1)

    def to_timeline(self, clip_time: float) -> float:
        return self.offset + self.nudge + clip_time * self.rate

    def to_clip(self, timeline_time: float) -> float:
        return (timeline_time - self.offset - self.nudge) / self.rate

    @property
    def timeline_start(self) -> float:
        return self.to_timeline(0.0)

    @property
    def timeline_end(self) -> float:
        return self.to_timeline(self.duration)


class SetlistItem(BaseModel):
    artist: str
    song: str
    start: float
    end: float | None = Field(None, description="defaults to the next song's start")


class ManualMoment(BaseModel):
    """A time staff marked by hand (V-3), optionally with a mood."""

    time: float
    mood: Mood | None = None


class Event(BaseModel):
    """Input of the pipeline, stored as event.json. Relative paths are relative to it."""

    name: str
    hashtag: str
    reference_audio: Path
    setlist: list[SetlistItem] = []
    clips: list[SyncedClip]
    marked: list[ManualMoment] = []


class Drop(BaseModel):
    time: float = Field(description="always one of MusicAnalysis.downbeats")
    strength: float = Field(ge=0, le=1)
    reason: str


class MusicAnalysis(BaseModel):
    duration: float
    tempo: float
    beats: list[float]
    downbeats: list[float] = Field(description="subset of beats: the 1 of each 4/4 bar")
    energy: list[float] = Field(description="0-1 for each beat, until the next beat")
    drops: list[Drop] = Field(description="in time order")


class Score(BaseModel):
    value: float = Field(ge=0, le=1)
    reason: str


class Window(BaseModel):
    """Scores of one short stretch of a clip, in clip time."""

    start: float
    end: float
    scores: dict[str, Score] = Field(
        description="by scorer name; a failed scorer is absent"
    )
    crop_x: float = Field(
        0.5, ge=0, le=1, description="subject center, share of frame width"
    )


class ClipAnalysis(BaseModel):
    """Windows are contiguous, in order, and cover the whole clip."""

    clip_id: str
    windows: list[Window]


class Moment(BaseModel):
    start: float = Field(description="on a downbeat")
    end: float = Field(description="on a downbeat")
    mood: Mood
    score: float
    drop: float | None = Field(
        None, description="timeline time of the main drop inside it"
    )
    contributors: list[str]
    song: str | None = None
    reasons: list[str] = []


class Transition(BaseModel):
    """How a segment begins.

    A crossfade is centered on the cut, so it borrows duration/2 of footage from each side.
    The others are a hard cut with an effect around it and need no extra footage.
    """

    kind: TransitionKind = "cut"
    duration: float = 0.0


class Segment(BaseModel):
    clip_id: str
    contributor: str
    start: float = Field(description="timeline time, on a beat")
    end: float = Field(description="timeline time, on a beat; the next segment's start")
    crop_x: float = Field(0.5, ge=0, le=1)
    transition: Transition = Transition()
    score: float
    reasons: list[str] = []
    slot: int | None = Field(None, description="the (first) slot it fills")


class Candidate(BaseModel):
    """One camera that could film one slot of the edit. A slot is a stretch between two
    cuts the planner chose, so the edit needs exactly one candidate per slot."""

    slot: int
    clip_id: str
    contributor: str
    start: float = Field(description="timeline time, on a beat")
    end: float = Field(description="timeline time, on a beat")
    crop_x: float = Field(0.5, ge=0, le=1)
    transition: Transition = Transition()
    is_drop: bool = False
    score: float
    reasons: list[str] = []
    suggested: bool = Field(False, description="the camera the automatic edit uses")


class Style(BaseModel):
    """The look of a video: a template (see templates.py) and the small edits on top of it.

    Changing it never changes the cuts or the cameras, so only the render repeats.
    """

    template: str = "classic"
    title: str | None = Field(
        None, max_length=60, description="None: the template's own; empty: no title"
    )
    intensity: float = Field(
        1.0, ge=0, le=1.5, description="strength of the effects, 0 = none"
    )
    look: Look | None = Field(None, description="None: the template's own")
    transitions: dict[int, TransitionKind] = Field(
        {}, description="how single slots begin, instead of the template's choice"
    )


class EditPlan(BaseModel):
    """Everything the render needs besides the event's files."""

    moment: Moment
    segments: list[Segment]
    caption: str
    candidates: list[Candidate] = Field(
        [], description="the cameras that could film each slot, best first"
    )
    beats: list[float] = Field([], description="timeline times inside the moment")
    drops: list[float] = Field([], description="the beats on which a drop hits")
    style: Style = Style()


# V table of the spec. 0 = ignored, 3 = strong. A new condition = a scorer + a line here.
WEIGHTS: dict[str, dict[Mood, float]] = {
    "sharpness": {"energetic": 2, "calm": 2},
    "exposure": {"energetic": 2, "calm": 2},
    "stability": {"energetic": 1, "calm": 3},
    "framing": {"energetic": 2, "calm": 2},
    "movement": {"energetic": 3, "calm": 0},
    "light_show": {"energetic": 3, "calm": 1},
}

MIN_SYNC_CONFIDENCE = 0.6
