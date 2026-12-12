"""Step 3: which 15-30 seconds to turn into a video."""

import itertools
from bisect import bisect_left

import numpy as np

from app.pipeline.models import (
    ClipAnalysis,
    Event,
    ManualMoment,
    Moment,
    Mood,
    MusicAnalysis,
    SyncedClip,
)
from app.pipeline.planner import timeline_windows, usable, usable_clips

MIN_LENGTH_S = 15.0
MAX_LENGTH_S = 30.0
MIN_PEOPLE = 2  # different people filming at every point
SLOT_S = 1.0

PEOPLE_FULL = 8  # people filming at once that earn the full people score
BEST_DROP_BARS = (2, 4)  # bars from the start to the drop that make the best build-up
LATE_DROP_BARS = 6
MIN_BARS_AFTER_DROP = 2
DROP_FACTORS = (1.0, 0.6, 0.3)  # in the best range, near it, far from it
NO_PAYOFF = 0.3  # factor for a drop with too little video after it
PHRASE_BARS = (8, 12, 16)
ENERGY_CHANGE = 0.25  # energy step at the end that counts as a natural ending
CHANGE_PHRASE = 0.6
END_BEATS = 4

SCORE_WEIGHTS = {
    "people": 0.35,
    "energy": 0.2,
    "drop": 0.2,
    "phrase": 0.1,
    "quality": 0.1,
    "short": 0.05,
}

TEMPO_LOW, TEMPO_HIGH = 90.0, 140.0
MOOD_WEIGHTS = (0.35, 0.45, 0.2)  # tempo, energy, drop
ENERGETIC_AT = 0.5
EPS = 1e-6


def find_moments(
    event: Event,
    music: MusicAnalysis,
    analyses: dict[str, ClipAnalysis],
    count: int = 3,
) -> list[Moment]:
    """Best moments first: staff-marked ones, then by score, never overlapping."""
    clips = usable_clips(event, analyses)
    if count < 1 or len({c.contributor for c in clips}) < MIN_PEOPLE:
        return []
    ctx = _Context(event, music, clips, analyses)
    candidates = ctx.candidates()
    chosen: list[Moment] = []

    def take(m: Moment) -> None:
        if len(chosen) < count and all(
            m.end <= o.start + EPS or m.start >= o.end - EPS for o in chosen
        ):
            chosen.append(m)

    for mark in event.marked:
        best = _best_marked(candidates, mark)
        if best:
            take(best)
    for m in sorted(candidates, key=lambda m: (-m.score, m.start, m.end)):
        take(m)
    return chosen


def _best_marked(candidates: list[Moment], mark: ManualMoment) -> Moment | None:
    around = [m for m in candidates if m.start - EPS <= mark.time <= m.end + EPS]
    if not around:
        return None
    best = max(around, key=lambda m: (m.score, -m.start, -m.end))
    update = {"reasons": ["marked by staff", *best.reasons]}
    if mark.mood:
        update["mood"] = mark.mood
    return best.model_copy(update=update)


class _Context:
    """Per-slot people and quality, per-beat energy, and the candidate generator."""

    def __init__(
        self,
        event: Event,
        music: MusicAnalysis,
        clips: list[SyncedClip],
        analyses: dict[str, ClipAnalysis],
    ) -> None:
        self.event, self.music, self.clips = event, music, clips
        self.n_slots = int(music.duration / SLOT_S) + 1
        mids = (np.arange(self.n_slots) + 0.5) * SLOT_S
        self.people = np.zeros(self.n_slots)
        self.quality = {
            "energetic": np.zeros(self.n_slots),
            "calm": np.zeros(self.n_slots),
        }
        who: list[set[str]] = [set() for _ in range(self.n_slots)]
        # (person, start, end) of footage that is usable in both moods, merged per clip
        self.spans: list[tuple[str, float, float]] = []
        for clip in clips:
            by_mood = {
                mood: timeline_windows(clip, analyses[clip.id], mood)
                for mood in self.quality
            }
            covered = (mids >= clip.timeline_start) & (mids <= clip.timeline_end)
            for mood, wins in by_mood.items():
                for w in wins:
                    if not usable(w):
                        continue
                    inside = covered & (mids >= w.start) & (mids < w.end)
                    self.quality[mood][inside] = np.maximum(
                        self.quality[mood][inside], w.value
                    )
            mine: list[list[float]] = []
            for energetic, calm in zip(
                by_mood["energetic"], by_mood["calm"], strict=True
            ):
                if not (usable(energetic) and usable(calm)):
                    continue
                start = max(energetic.start, clip.timeline_start)
                end = min(energetic.end, clip.timeline_end)
                if end <= start:
                    continue
                if mine and start <= mine[-1][1] + EPS:
                    mine[-1][1] = max(mine[-1][1], end)
                else:
                    mine.append([start, end])
            for start, end in mine:
                self.spans.append((clip.contributor, start, end))
                for i in np.flatnonzero((mids >= start) & (mids < end)):
                    who[i].add(clip.contributor)
        self.people = np.array([len(s) for s in who], dtype=float)
        self.beat_times = np.array(music.beats)
        self.energy = np.array(music.energy)
        self.songs = self._song_ranges()

    def _song_ranges(self) -> list[tuple[float, float, str]]:
        items = sorted(self.event.setlist, key=lambda i: i.start)
        out = []
        for k, item in enumerate(items):
            end = (
                item.end
                if item.end is not None
                else (items[k + 1].start if k + 1 < len(items) else float("inf"))
            )
            out.append((item.start, end, item.song))
        return out

    def candidates(self) -> list[Moment]:
        downs = self.music.downbeats
        out = []
        for i, a in enumerate(downs):
            for j in range(i + 1, len(downs)):
                b = downs[j]
                if b - a > MAX_LENGTH_S + EPS:
                    break
                if b - a < MIN_LENGTH_S - EPS:
                    continue
                moment = self._moment(a, b, j - i)
                if moment:
                    out.append(moment)
        return out

    def _moment(self, a: float, b: float, bars: int) -> Moment | None:
        song = None
        if self.songs:
            inside = [s for s in self.songs if s[0] - EPS <= a and b <= s[1] + EPS]
            if not inside:
                return None  # crosses a song boundary or lies outside every song
            song = inside[0][2]
        if not self._covered(a, b):
            return None
        first, last = int(a / SLOT_S), min(int(np.ceil(b / SLOT_S)), self.n_slots)
        energy = self._mean_energy(a, b)
        drop, drop_value = self._best_drop(a, b, bars)
        mood = _mood(self._tempo(a, b), energy, drop.strength if drop else 0.0)
        quality = self.quality[mood][first:last]
        if len(quality) == 0 or quality.min() <= 0:
            return None  # a stretch no camera has usable footage for
        parts = {
            "people": min(self.people[first:last].mean(), PEOPLE_FULL) / PEOPLE_FULL,
            "energy": energy,
            "drop": drop_value,
            "phrase": self._phrase(b, bars),
            "quality": float(quality.mean()),
            "short": float(
                np.clip((MAX_LENGTH_S - (b - a)) / (MAX_LENGTH_S - MIN_LENGTH_S), 0, 1)
            ),
        }
        score = sum(SCORE_WEIGHTS[k] * v for k, v in parts.items())
        return Moment(
            start=a,
            end=b,
            mood=mood,
            score=float(score),
            drop=drop.time if drop else None,
            contributors=self._contributors(a, b),
            song=song,
            reasons=self._reasons(parts, drop, a, first, last),
        )

    def _covered(self, a: float, b: float) -> bool:
        """At least MIN_PEOPLE different people have usable footage at every point of [a, b]."""
        near = [s for s in self.spans if s[2] > a and s[1] < b]
        points = sorted({a, b, *(t for s in near for t in s[1:] if a < t < b)})
        for x, y in itertools.pairwise(points):
            mid = (x + y) / 2
            if len({who for who, s, e in near if s <= mid <= e}) < MIN_PEOPLE:
                return False
        return True

    def _tempo(self, a: float, b: float) -> float:
        """Tempo of the beats inside the moment (the file may hold songs of several tempi)."""
        lo, hi = (
            bisect_left(self.music.beats, a - EPS),
            bisect_left(self.music.beats, b + EPS),
        )
        gaps = np.diff(self.music.beats[lo:hi])
        return 60.0 / float(np.median(gaps)) if len(gaps) else self.music.tempo

    def _mean_energy(self, a: float, b: float) -> float:
        lo, hi = (
            bisect_left(self.music.beats, a - EPS),
            bisect_left(self.music.beats, b - EPS),
        )
        return float(self.energy[lo:hi].mean()) if hi > lo else 0.0

    def _best_drop(self, a: float, b: float, bars: int):
        """The drop inside [a, b) that makes the best moment, and its value 0-1."""
        bar = (b - a) / bars
        best, best_value = None, 0.0
        for d in self.music.drops:
            if not a - EPS <= d.time < b - EPS:
                continue
            before = (d.time - a) / bar
            if BEST_DROP_BARS[0] - EPS <= before <= BEST_DROP_BARS[1] + EPS:
                factor = DROP_FACTORS[0]
            elif 1 - EPS <= before <= LATE_DROP_BARS + EPS:
                factor = DROP_FACTORS[1]
            else:
                factor = DROP_FACTORS[2]
            if (b - d.time) / bar < MIN_BARS_AFTER_DROP - EPS:
                factor *= NO_PAYOFF
            if d.strength * factor > best_value or best is None:
                best, best_value = d, d.strength * factor
        return best, best_value

    def _phrase(self, b: float, bars: int) -> float:
        """Whole 8/12/16-bar phrases, or an ending where the energy changes."""
        whole = 1.0 if bars in PHRASE_BARS else 0.0
        k = bisect_left(self.music.beats, b - EPS)
        before, after = (
            self.energy[max(k - END_BEATS, 0) : k],
            self.energy[k : k + END_BEATS],
        )
        if (
            len(before)
            and len(after)
            and abs(after.mean() - before.mean()) >= ENERGY_CHANGE
        ):
            return max(whole, CHANGE_PHRASE)
        return whole

    def _contributors(self, a: float, b: float) -> list[str]:
        near = sorted(
            (s for s in self.spans if s[2] > a and s[1] < b), key=lambda s: s[1]
        )
        return list(dict.fromkeys(who for who, _, _ in near))

    def _reasons(
        self, parts: dict[str, float], drop, a: float, first: int, last: int
    ) -> list[str]:
        out = [f"{int(self.people[first:last].max())} people filming"]
        if drop and parts["drop"] > 0.3:
            out.append(f"drop {(drop.time - a):.0f} s in")
        if parts["energy"] > 0.6:
            out.append("high energy")
        return out


def _mood(tempo: float, energy: float, drop: float) -> Mood:
    """Energetic if tempo, loudness and a drop together are high enough."""
    tempo_part = float(np.clip((tempo - TEMPO_LOW) / (TEMPO_HIGH - TEMPO_LOW), 0, 1))
    score = (
        MOOD_WEIGHTS[0] * tempo_part + MOOD_WEIGHTS[1] * energy + MOOD_WEIGHTS[2] * drop
    )
    return "energetic" if score >= ENERGETIC_AT else "calm"
