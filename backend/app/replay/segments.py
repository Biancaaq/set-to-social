"""Find where each artist and song starts and ends on a sync group's timeline.

A recognition service names the song in a short snippet, so the group's timeline is
sampled every `stride` seconds and neighbouring snippets with the same answer become
one song. The edge between two songs is then narrowed with a few extra lookups, so a
jump lands near where the song really starts and not up to a stride early.
"""

from collections.abc import Callable
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

from app.replay.recognize import SNIPPET_SECONDS, Match, Recognizer, snippet

STRIDE_SECONDS = 45.0
MIN_SNIPPETS = 2  # a song needs its name heard at least this often
REFINE_STEPS = 2  # lookups per edge: each halves the doubt about where it is

# Where to read the sound of the group's timeline at time t: a file and the time in it.
SourceAt = Callable[[float], tuple[Path, float] | None]


@dataclass
class Found:
    start: float
    end: float
    artist: str | None
    title: str | None

    @property
    def source(self) -> str:
        return "recognized" if self.title else "unknown"


@dataclass
class _Run:
    first: float  # start of the first snippet
    last_end: float  # end of the last snippet
    match: Match | None
    snippets: int = 1


def _same(a: Match | None, b: Match | None) -> bool:
    return a is not None and b is not None and a.key == b.key


def _probe(centre: float, source_at: SourceAt, recognizer: Recognizer) -> Match | None:
    """The song heard around `centre`, or None: unknown, or no footage there."""
    found = source_at(centre)
    if found is None:
        return None
    path, local = found
    return recognizer.recognize(snippet(path, local - SNIPPET_SECONDS / 2))


def _runs(samples: list[tuple[float, Match | None]]) -> list[_Run]:
    runs: list[_Run] = []
    for centre, match in samples:
        first, end = centre - SNIPPET_SECONDS / 2, centre + SNIPPET_SECONDS / 2
        last = runs[-1] if runs else None
        if last and (
            _same(last.match, match) or (last.match is None and match is None)
        ):
            last.last_end = end
            last.snippets += 1
        else:
            runs.append(_Run(first, end, match))
    return _settle(runs)


def _settle(runs: list[_Run]) -> list[_Run]:
    """Merge answers heard only once into the song next to them.

    On live sound the service often names the same song differently from one snippet
    to the next (a remix, a live version, another song entirely). A real song lasts
    several minutes, so a name heard once between its neighbours' is a doubt, not a
    song of its own: the stretch goes to the neighbour with more evidence.
    """
    runs = [*runs]
    while len(runs) > 1:
        once = [i for i, run in enumerate(runs) if run.snippets < MIN_SNIPPETS]
        if not once:
            break
        i = min(once, key=lambda k: runs[k].snippets)
        before = runs[i - 1] if i > 0 else None
        after = runs[i + 1] if i + 1 < len(runs) else None
        into = (
            before
            if after is None or (before and before.snippets >= after.snippets)
            else after
        )
        assert into is not None
        into.first = min(into.first, runs[i].first)
        into.last_end = max(into.last_end, runs[i].last_end)
        into.snippets += runs[i].snippets
        del runs[i]
        # Two neighbours that now say the same thing are one song.
        joined: list[_Run] = []
        for run in runs:
            last = joined[-1] if joined else None
            if last and (
                _same(last.match, run.match)
                or (last.match is None and run.match is None)
            ):
                last.last_end = run.last_end
                last.snippets += run.snippets
            else:
                joined.append(run)
        runs = joined
    return runs


def _edge(
    a: _Run, b: _Run, source_at: SourceAt, recognizer: Recognizer, steps: int
) -> float:
    """Where song `a` gives way to song `b`, between the end of a's last snippet and
    the start of b's first."""
    lo, hi = a.last_end, b.first
    if a.match is None or b.match is None:
        return (lo + hi) / 2
    for _ in range(steps):
        if hi - lo <= SNIPPET_SECONDS:
            break
        mid = (lo + hi) / 2
        heard = _probe(mid, source_at, recognizer)
        if _same(heard, a.match):
            lo = mid
        elif _same(heard, b.match):
            hi = mid
        else:
            break
    return (lo + hi) / 2


def find_songs(
    span: tuple[float, float],
    source_at: SourceAt,
    recognizer: Recognizer | None,
    *,
    stride: float = STRIDE_SECONDS,
    refine: int = REFINE_STEPS,
) -> list[Found]:
    """The songs between `span` start and end (seconds on the group's timeline).

    Without a recognizer the whole span is one song of unknown name, for staff to name.
    """
    start, end = span
    if recognizer is None or end <= start:
        return [Found(start, end, None, None)]
    samples: list[tuple[float, Match | None]] = []
    centre = start + SNIPPET_SECONDS / 2
    while True:
        samples.append((centre, _probe(centre, source_at, recognizer)))
        centre += stride
        if centre + SNIPPET_SECONDS / 2 > end:
            break
    runs = _runs(samples)
    edges = [start]
    edges += [_edge(a, b, source_at, recognizer, refine) for a, b in pairwise(runs)]
    edges.append(end)
    return [
        Found(
            edges[i],
            edges[i + 1],
            (run.match.artist or None) if run.match else None,
            run.match.title if run.match else None,
        )
        for i, run in enumerate(runs)
    ]
