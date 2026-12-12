"""Step 4: which camera when. Cuts on beats, angles chosen by beam search.

Everything here works in timeline time; clip windows are converted once.
"""

import itertools
from bisect import bisect_left
from typing import NamedTuple

import numpy as np

from app.pipeline.models import (
    MIN_SYNC_CONFIDENCE,
    WEIGHTS,
    Candidate,
    ClipAnalysis,
    EditPlan,
    Event,
    Moment,
    Mood,
    MusicAnalysis,
    Segment,
    SyncedClip,
    Transition,
)

CALM_BEATS = 8
ENERGETIC_BEATS = 4
FAST_BEATS = 2  # energetic cut length while energy is high
HIGH_ENERGY = 0.7
PRE_DROP_BEATS = 4  # 2-beat cuts in the bar before a drop
MIN_SEGMENT_BEATS = 2

# 2-beat cuts need this many different people with usable footage, run at most
# FAST_RUN_BEATS, and are followed by REST_BEATS of 4-beat cuts
FAST_MIN_PEOPLE = 4
FAST_RUN_BEATS = 16
REST_BEATS = 16

CROSSFADE_S = 0.5
DROP_TRANSITION_S = 0.25
# the drops of an event take these in turn
DROP_KINDS = ("flash", "zoom", "whip")
MAX_TRANSITION_SHARE = 0.5  # of the shorter neighboring segment

NEUTRAL_SCORE = 0.5  # a window no scorer could judge
CRITICAL_SCORERS = ("sharpness", "exposure")
CRITICAL_LOW = 0.1  # below this on a critical scorer the window is unusable
MIN_USABLE = 0.25  # a window valued lower than this is not footage anybody could use
# Violent shaking is penalized, not forbidden: handheld clips (about 0.16) stay as they are.
SHAKY_BELOW = 0.1  # stability under this is scaled down ...
SHAKY_FACTOR = 0.5  # ... to this share of the value at stability 0
GATE = 0.1  # factor applied to such a window
WORST_SHARE = 0.25  # how much the worst window counts besides the average
GATED_SEGMENT = 0.3  # factor for a segment containing an unusable window

AUTHOR_DECAY = 0.85  # per earlier use of the same person
NEW_AUTHOR_BONUS = 0.05
DROP_WEIGHT = 2.0  # the segment starting on a drop counts double
BEAM_WIDTH = 12
# Staff can choose between the cameras of a slot: up to this many are offered for each, the
# automatic pick first. Fewer when fewer cameras cover that slot.
SURPLUS_PER_SLOT = 3
MAX_REASONS = 3
REASON_MIN = 0.4  # a scorer must rate the segment at least this to be named
EPS = 1e-6


class TimedWindow(NamedTuple):
    start: float  # timeline time
    end: float
    value: float
    critical: bool
    crop_x: float
    reasons: dict[str, tuple[float, str]]  # scorer -> (value, reason)


class Option(NamedTuple):
    clip: int
    score: float
    windows: list[tuple[TimedWindow, float]]  # window, overlap in seconds


def usable_clips(event: Event, analyses: dict[str, ClipAnalysis]) -> list[SyncedClip]:
    """Trusted clips that have scores, in event order."""
    return [
        c
        for c in event.clips
        if c.confidence >= MIN_SYNC_CONFIDENCE
        and c.id in analyses
        and analyses[c.id].windows
    ]


def window_value(scores: dict[str, float], mood: Mood) -> tuple[float, bool]:
    """Weighted average over the scorers present, and whether the window is unusable."""
    known = {n: v for n, v in scores.items() if n in WEIGHTS}
    if not known:
        return NEUTRAL_SCORE, False
    total = sum(WEIGHTS[n][mood] for n in known)
    if total > 0:
        value = sum(WEIGHTS[n][mood] * v for n, v in known.items()) / total
    else:
        value = sum(known.values()) / len(known)
    critical = any(known.get(n, 1.0) < CRITICAL_LOW for n in CRITICAL_SCORERS)
    shake = min(known.get("stability", 1.0) / SHAKY_BELOW, 1.0)
    value *= SHAKY_FACTOR + (1 - SHAKY_FACTOR) * shake
    return (value * GATE if critical else value), critical


def timeline_windows(
    clip: SyncedClip, analysis: ClipAnalysis, mood: Mood
) -> list[TimedWindow]:
    """The clip's scored windows on the timeline clock."""
    out = []
    for w in analysis.windows:
        value, critical = window_value({n: s.value for n, s in w.scores.items()}, mood)
        reasons = {n: (s.value, s.reason) for n, s in w.scores.items() if n in WEIGHTS}
        out.append(
            TimedWindow(
                clip.to_timeline(w.start),
                clip.to_timeline(w.end),
                value,
                critical,
                w.crop_x,
                reasons,
            )
        )
    return out


def usable(w: TimedWindow) -> bool:
    return not w.critical and w.value >= MIN_USABLE


def build_plan(
    event: Event,
    music: MusicAnalysis,
    analyses: dict[str, ClipAnalysis],
    moment: Moment,
    surplus: int = SURPLUS_PER_SLOT,
    beats_per_cut: int | None = None,
) -> EditPlan:
    """Cut points, camera per cut, transitions and caption for one moment.

    `candidates` lists up to `surplus` cameras for every cut-to-cut slot, so staff can pick
    among them (see segments_from_picks). `beats_per_cut` is a template's fixed pace; without
    it the pace follows the mood and the energy.
    """
    clips = usable_clips(event, analyses)
    if not clips:
        raise ValueError(
            f"no clip with scores and sync confidence >= {MIN_SYNC_CONFIDENCE}"
        )
    beats = [b for b in music.beats if moment.start - EPS <= b <= moment.end + EPS]
    if len(beats) < 2:
        raise ValueError(
            f"moment {moment.start:.1f}-{moment.end:.1f}s has fewer than 2 beats"
        )
    first = bisect_left(music.beats, moment.start - EPS)
    energy = music.energy[first : first + len(beats)]
    drops = _drop_indices(beats, music, moment)
    windows = [timeline_windows(c, analyses[c.id], moment.mood) for c in clips]
    crowd = _crowd(clips, windows, beats)
    cuts = _cut_indices(
        len(beats) - 1, energy, crowd, drops, moment.mood, beats_per_cut
    )
    spans = [(beats[a], beats[b]) for a, b in itertools.pairwise(cuts)]
    is_drop = [c in drops for c in cuts[:-1]]
    transitions = _transitions(spans, is_drop, moment.mood, music)
    options = _options(clips, windows, spans, transitions)
    choice = _beam(clips, options, is_drop)
    segments = _segments(clips, choice, spans, transitions, is_drop, moment.mood)
    candidates = _candidates(
        clips, options, choice, spans, transitions, is_drop, moment.mood, surplus
    )
    return EditPlan(
        moment=moment,
        segments=segments,
        caption=caption(event, moment, segments, clips),
        candidates=candidates,
        beats=beats,
        drops=[beats[i] for i in sorted(drops)],
    )


def _candidates(
    clips: list[SyncedClip],
    options: list[list[Option]],
    choice: list[Option],
    spans: list[tuple[float, float]],
    transitions: list[Transition],
    is_drop: list[bool],
    mood: Mood,
    surplus: int,
) -> list[Candidate]:
    """Per slot the automatic pick, then the best of the other cameras, at most `surplus`.

    Black or blurred cameras are left out when anything else covers the slot, as in _beam.
    """
    out = []
    for k, opts in enumerate(options):
        pool = [o for o in opts if not _gated(o)] or opts
        others = sorted(
            (o for o in pool if o.clip != choice[k].clip), key=lambda o: -o.score
        )
        for o in [choice[k], *others][: max(surplus, 1)]:
            out.append(
                Candidate(
                    slot=k,
                    clip_id=clips[o.clip].id,
                    contributor=clips[o.clip].contributor,
                    start=spans[k][0],
                    end=spans[k][1],
                    crop_x=float(np.median([w.crop_x for w, _ in o.windows])),
                    transition=transitions[k],
                    is_drop=is_drop[k],
                    score=o.score,
                    reasons=_reasons(o.windows, mood),
                    suggested=o is choice[k],
                )
            )
    return out


def segments_from_picks(picks: list[Candidate]) -> list[Segment]:
    """The segments of an edit made of one chosen candidate per slot, in slot order.

    Whatever the choice, the cuts stay on the planner's beats and a transition keeps the
    slot's camera coverage it was checked against. Neighbors on the same camera are merged
    (except at a drop), as for the automatic plan, so nobody sees the same camera cut to
    itself.
    """
    if [p.slot for p in picks] != list(range(len(picks))):
        raise ValueError("a pick is needed for every slot, in order")
    groups: list[list[Candidate]] = []
    for pick in picks:
        if groups and groups[-1][-1].clip_id == pick.clip_id and not pick.is_drop:
            groups[-1].append(pick)
        else:
            groups.append([pick])
    out = []
    for g in groups:
        reasons: list[str] = []
        for p in g:
            reasons += [r for r in p.reasons if r not in reasons]
        out.append(
            Segment(
                clip_id=g[0].clip_id,
                contributor=g[0].contributor,
                start=g[0].start,
                end=g[-1].end,
                crop_x=float(np.median([p.crop_x for p in g])),
                transition=g[0].transition,
                score=float(
                    np.average(
                        [p.score for p in g], weights=[p.end - p.start for p in g]
                    )
                ),
                reasons=reasons[:MAX_REASONS],
                slot=g[0].slot,
            )
        )
    return out


def _drop_indices(beats: list[float], music: MusicAnalysis, moment: Moment) -> set[int]:
    """Beat indices (inside the moment, not at its ends) where a drop hits."""
    times = [d.time for d in music.drops]
    if moment.drop is not None:
        times.append(moment.drop)
    out = set()
    for t in times:
        if moment.start + EPS < t < moment.end - EPS:
            idx = int(np.argmin(np.abs(np.array(beats) - t)))
            if 0 < idx < len(beats) - 1:
                out.add(idx)
    return out


def _crowd(
    clips: list[SyncedClip], windows: list[list[TimedWindow]], beats: list[float]
) -> list[int]:
    """Different people with usable footage at each beat."""
    out = []
    for t in beats:
        who = {
            c.contributor
            for c, wins in zip(clips, windows, strict=True)
            if any(w.start <= t < w.end and usable(w) for w in wins)
            and c.timeline_start <= t <= c.timeline_end
        }
        out.append(len(who))
    return out


def _cut_indices(
    last: int,
    energy: list[float],
    crowd: list[int],
    drops: set[int],
    mood: Mood,
    beats_per_cut: int | None = None,
) -> list[int]:
    """Beat indices of the cuts, from 0 to last. Every drop is one.

    Energetic: 4-beat cuts; 2-beat cuts while energy is high and enough people have footage,
    for at most FAST_RUN_BEATS and then a rest; always 2-beat in the bar before a drop and a
    held 4-beat shot after it. With `beats_per_cut` every cut has that length instead.
    """
    cuts = [0]
    i = run = rest_until = 0
    while i < last:
        if beats_per_cut is not None:
            step = beats_per_cut
        elif mood == "calm":
            step = CALM_BEATS
        elif any(d - PRE_DROP_BEATS <= i < d for d in drops):
            step = FAST_BEATS
        elif i in drops:
            step = ENERGETIC_BEATS
        else:
            fast = (
                i < len(energy)
                and energy[i] >= HIGH_ENERGY
                and crowd[i] >= FAST_MIN_PEOPLE
                and i >= rest_until
            )
            step = FAST_BEATS if fast else ENERGETIC_BEATS
            run = run + step if fast else 0
        nxt = i + step
        for d in sorted(drops):
            if i < d < nxt:
                nxt = d
            elif (
                mood == "energetic"
                and beats_per_cut is None
                and i < d - PRE_DROP_BEATS < nxt
                and d - PRE_DROP_BEATS - i >= MIN_SEGMENT_BEATS
            ):
                nxt = d - PRE_DROP_BEATS
        nxt = last if last - nxt < MIN_SEGMENT_BEATS else min(nxt, last)
        if run >= FAST_RUN_BEATS:
            run, rest_until = 0, nxt + REST_BEATS
        cuts.append(nxt)
        i = nxt
    return cuts


def _transitions(
    spans: list[tuple[float, float]],
    is_drop: list[bool],
    mood: Mood,
    music: MusicAnalysis,
) -> list[Transition]:
    """How each segment begins; the first is always a cut."""
    out = [Transition()]
    for k in range(1, len(spans)):
        if mood == "calm":
            kind, wanted = "crossfade", CROSSFADE_S
        elif is_drop[k]:
            order = sum(d.time < spans[k][0] - EPS for d in music.drops)
            kind, wanted = DROP_KINDS[order % len(DROP_KINDS)], DROP_TRANSITION_S
        else:
            out.append(Transition())
            continue
        shortest = min(spans[k - 1][1] - spans[k - 1][0], spans[k][1] - spans[k][0])
        out.append(
            Transition(kind=kind, duration=min(wanted, MAX_TRANSITION_SHARE * shortest))
        )
    return out


def _segment_option(
    ci: int, wins: list[TimedWindow], start: float, end: float
) -> Option | None:
    """Score of one clip over [start, end] timeline, or None if it has no window there."""
    used = [(w, min(w.end, end) - max(w.start, start)) for w in wins]
    used = [(w, o) for w, o in used if o > EPS]
    if not used:
        return None
    total = sum(o for _, o in used)
    mean = sum(w.value * o for w, o in used) / total
    score = (1 - WORST_SHARE) * mean + WORST_SHARE * min(w.value for w, _ in used)
    if any(w.critical for w, _ in used):
        score *= GATED_SEGMENT
    return Option(ci, score, used)


def _options(
    clips: list[SyncedClip],
    windows: list[list[TimedWindow]],
    spans: list[tuple[float, float]],
    transitions: list[Transition],
) -> list[list[Option]]:
    """Cameras that can cover each segment plus half of its two transitions.

    A segment nobody covers that way loses its transitions (they become cuts) before we give up.
    """
    while True:
        out = []
        for k, (start, end) in enumerate(spans):
            before = transitions[k].duration / 2
            after = transitions[k + 1].duration / 2 if k + 1 < len(spans) else 0.0
            opts = []
            for ci, clip in enumerate(clips):
                if (
                    clip.timeline_start <= start - before + EPS
                    and end + after <= clip.timeline_end + EPS
                ):
                    option = _segment_option(ci, windows[ci], start, end)
                    if option:
                        opts.append(option)
            if not opts:
                if before or after:
                    transitions[k] = Transition()
                    if k + 1 < len(spans):
                        transitions[k + 1] = Transition()
                    break
                raise ValueError(
                    f"no camera covers {start:.1f}-{end:.1f}s of the timeline"
                )
            out.append(opts)
        else:
            return out


def _gated(option: Option) -> bool:
    return any(w.critical for w, _ in option.windows)


def _beam(
    clips: list[SyncedClip], options: list[list[Option]], is_drop: list[bool]
) -> list[Option]:
    """Best sequence of options: scores, fewer repeats of a person, never the same camera twice."""
    beam: list[tuple[float, tuple[Option, ...], dict[str, int]]] = [(0.0, (), {})]
    for k, opts in enumerate(options):
        weight = DROP_WEIGHT if is_drop[k] else 1.0
        grown = {}
        for total, seq, uses in beam:
            last = seq[-1].clip if seq else None
            pool = [o for o in opts if not _gated(o)] or opts
            allowed = [o for o in pool if o.clip != last] or pool
            for o in allowed:
                who = clips[o.clip].contributor
                n = uses.get(who, 0)
                gain = o.score * AUTHOR_DECAY**n + (NEW_AUTHOR_BONUS if n == 0 else 0.0)
                state = (total + weight * gain, seq + (o,), {**uses, who: n + 1})
                key = (o.clip, tuple(sorted(state[2].items())))
                if key not in grown or state[0] > grown[key][0]:
                    grown[key] = state
        beam = sorted(grown.values(), key=lambda s: (-s[0], [o.clip for o in s[1]]))[
            :BEAM_WIDTH
        ]
    return list(beam[0][1])


def _segments(
    clips: list[SyncedClip],
    choice: list[Option],
    spans: list[tuple[float, float]],
    transitions: list[Transition],
    is_drop: list[bool],
    mood: Mood,
) -> list[Segment]:
    """Merge neighbors that ended up on the same camera (except at a drop) and describe each."""
    groups: list[list[int]] = []
    for k, o in enumerate(choice):
        if groups and choice[groups[-1][-1]].clip == o.clip and not is_drop[k]:
            groups[-1].append(k)
        else:
            groups.append([k])
    out = []
    for g in groups:
        opts = [choice[k] for k in g]
        clip = clips[opts[0].clip]
        used = [wo for o in opts for wo in o.windows]
        durations = [spans[k][1] - spans[k][0] for k in g]
        out.append(
            Segment(
                clip_id=clip.id,
                contributor=clip.contributor,
                start=spans[g[0]][0],
                end=spans[g[-1]][1],
                crop_x=float(np.median([w.crop_x for w, _ in used])),
                transition=transitions[g[0]],
                score=float(np.average([o.score for o in opts], weights=durations)),
                reasons=_reasons(used, mood),
                slot=g[0],
            )
        )
    return out


def _reasons(used: list[tuple[TimedWindow, float]], mood: Mood) -> list[str]:
    """The reasons of the scorers that helped most, from their best window."""
    totals = sum(o for _, o in used)
    gain: dict[str, float] = {}
    best: dict[str, tuple[float, str]] = {}
    for w, o in used:
        for name, (value, reason) in w.reasons.items():
            gain[name] = gain.get(name, 0.0) + WEIGHTS[name][mood] * value * o / totals
            if name not in best or value > best[name][0]:
                best[name] = (value, reason)
    ranked = sorted(gain, key=lambda n: (-gain[n], n))
    out: list[str] = []
    for name in ranked:
        reason = best[name][1]
        if (
            reason
            and reason not in out
            and best[name][0] >= REASON_MIN
            and gain[name] > 0
        ):
            out.append(reason)
    return out[:MAX_REASONS]


def caption(
    event: Event, moment: Moment, segments: list[Segment], clips: list[SyncedClip]
) -> str:
    """Song and artist, credits in order of appearance, hashtag."""
    lines = []
    song, artist = moment.song, None
    for i, item in enumerate(event.setlist):
        end = (
            item.end
            if item.end is not None
            else (event.setlist[i + 1].start if i + 1 < len(event.setlist) else None)
        )
        if item.start - EPS <= moment.start and (end is None or moment.start < end):
            song, artist = item.song, item.artist
            break
    if song and artist:
        lines.append(f"{song} by {artist}")
    elif song or artist:
        lines.append(song or artist or "")
    handles: dict[str, str | None] = {}
    by_clip = {c.id: c for c in clips}
    for s in segments:
        handle = by_clip[s.clip_id].handle
        if s.contributor not in handles or handles[s.contributor] is None:
            handles[s.contributor] = handle
    named = [h if h.startswith("@") else f"@{h}" for h in handles.values() if h]
    others = sum(1 for h in handles.values() if not h)
    credit = _credit(named, others)
    if credit:
        lines.append(credit)
    tag = event.hashtag.strip()
    if tag:
        lines.append(tag if tag.startswith("#") else f"#{tag}")
    return "\n".join(lines)


def _credit(named: list[str], others: int) -> str:
    fans = (
        f"{others} other fan{'s' if others != 1 else ''}"
        if named
        else f"{others} fan{'s' if others != 1 else ''}"
    )
    parts = named + ([fans] if others else [])
    if not parts:
        return ""
    if len(parts) == 1:
        return f"Filmed by {parts[0]}"
    return f"Filmed by {', '.join(parts[:-1])} and {parts[-1]}"
