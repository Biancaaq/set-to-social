"""Hand-built pipeline objects for the moments and planner tests."""

from pathlib import Path

from app.pipeline.models import (
    ClipAnalysis,
    Drop,
    Event,
    MusicAnalysis,
    Score,
    SetlistItem,
    SyncedClip,
    Window,
)

GOOD = {
    "sharpness": 0.8,
    "exposure": 0.8,
    "stability": 0.8,
    "framing": 0.8,
    "movement": 0.8,
    "light_show": 0.8,
}


def make_music(
    bpm=120.0, bars=64, drops=(), energy=0.7, duration=None
) -> MusicAnalysis:
    """Steady 4/4 music from t=0. Drops are bar numbers; energy a number or a function of the bar."""
    beat = 60.0 / bpm
    beats = [i * beat for i in range(bars * 4)]
    level = energy if callable(energy) else (lambda _bar: energy)
    return MusicAnalysis(
        duration=duration or bars * 4 * beat,
        tempo=bpm,
        beats=beats,
        downbeats=beats[::4],
        energy=[level(i // 4) for i in range(len(beats))],
        drops=[
            Drop(time=beats[b * 4], strength=0.9, reason="bass returns") for b in drops
        ],
    )


def make_clip(
    cid, who, start, end, handle=None, confidence=1.0, nudge=0.0, rate=1.0
) -> SyncedClip:
    """A clip that covers timeline [start, end] (before nudge)."""
    return SyncedClip(
        id=cid,
        contributor=who,
        handle=handle,
        original=Path(f"{cid}.mp4"),
        proxy=Path(f"{cid}_proxy.mp4"),
        duration=(end - start) / rate,
        offset=start,
        rate=rate,
        nudge=nudge,
        confidence=confidence,
    )


def make_analysis(
    clip: SyncedClip, scores=None, per_window=None, crop_x=0.5, reason="steady camera"
):
    """1-second windows over the whole clip. per_window(i) can return a dict of values or None."""
    windows = []
    for i in range(int(clip.duration)):
        values = (
            per_window(i) if per_window else (scores if scores is not None else GOOD)
        )
        windows.append(
            Window(
                start=i,
                end=i + 1,
                scores={
                    n: Score(value=v, reason=f"{reason} ({n})")
                    for n, v in (values or {}).items()
                },
                crop_x=crop_x,
            )
        )
    return ClipAnalysis(clip_id=clip.id, windows=windows)


def make_event(clips, setlist=(), hashtag="#sunset", marked=()) -> Event:
    return Event(
        name="Test",
        hashtag=hashtag,
        reference_audio=Path("ref.wav"),
        setlist=list(setlist),
        clips=list(clips),
        marked=list(marked),
    )


def song(artist, title, start, end=None) -> SetlistItem:
    return SetlistItem(artist=artist, song=title, start=start, end=end)
