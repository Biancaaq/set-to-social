"""run.py: caching, the setlist reaching the music step, cleanup of old output, broken clips."""

import json
import os
from pathlib import Path

import pytest

from app.pipeline import run
from app.pipeline.models import (
    ClipAnalysis,
    EditPlan,
    Moment,
    MusicAnalysis,
    Segment,
    Window,
)


class Stubs:
    """Replaces the heavy steps and records what was called."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.failing_videos: set[int] = set()
        self.moments = 2

    def music(self, path: Path, starts: list[float]) -> MusicAnalysis:
        self.calls.append(("music", list(starts)))
        return MusicAnalysis(
            duration=10, tempo=120, beats=[0], downbeats=[0], energy=[0.5], drops=[]
        )

    def proxy(self, original: Path, proxy: Path) -> None:
        if original.read_bytes() == b"broken":
            raise ValueError("cannot decode")
        self.calls.append(("proxy", original.name))
        proxy.parent.mkdir(exist_ok=True)
        proxy.write_bytes(b"proxy")

    def clip(self, clip) -> ClipAnalysis:
        self.calls.append(("scores", clip.id))
        return ClipAnalysis(
            clip_id=clip.id, windows=[Window(start=0, end=1, scores={})]
        )

    def find(self, event, music, analyses, count) -> list[Moment]:
        self.calls.append(("moments", sorted(analyses)))
        return [
            Moment(start=i, end=i + 1, mood="calm", score=1, contributors=[])
            for i in range(min(count, self.moments))
        ]

    def plan(self, event, music, analyses, moment, beats_per_cut=None) -> EditPlan:
        segment = Segment(
            clip_id=event.clips[0].id,
            contributor="c",
            start=moment.start,
            end=moment.end,
            score=1,
        )
        return EditPlan(moment=moment, segments=[segment], caption="")

    def render(self, event, plan, output: Path) -> None:
        number = int(plan.moment.start) + 1
        if number in self.failing_videos:
            raise RuntimeError("encoder died")
        output.write_bytes(b"video")


@pytest.fixture
def stubs(monkeypatch: pytest.MonkeyPatch) -> Stubs:
    s = Stubs()
    monkeypatch.setattr(run, "analyze_music", s.music)
    monkeypatch.setattr(run, "make_proxy", s.proxy)
    monkeypatch.setattr(run, "analyze_clip", s.clip)
    monkeypatch.setattr(run, "find_moments", s.find)
    monkeypatch.setattr(run, "build_plan", s.plan)
    monkeypatch.setattr(run, "render", s.render)
    return s


@pytest.fixture
def event_json(tmp_path: Path) -> Path:
    """An event with relative paths, a two-song setlist (given out of order) and three clips."""
    folder = tmp_path / "event"
    (folder / "clips").mkdir(parents=True)
    (folder / "ref.wav").write_bytes(b"audio")
    clips = []
    for name, content in (("a", b"ok"), ("b", b"ok"), ("bad", b"broken")):
        (folder / "clips" / f"{name}.mp4").write_bytes(content)
        clips.append({"id": name, "contributor": name, "original": f"clips/{name}.mp4",
                      "proxy": f"proxies/{name}.mp4", "duration": 5.0, "offset": 0.0})  # fmt: skip
    setlist = [
        {"artist": "x", "song": "two", "start": 100.0},
        {"artist": "x", "song": "one", "start": 0.0},
    ]
    path = folder / "event.json"
    path.write_text(
        json.dumps(
            {
                "name": "t",
                "hashtag": "#t",
                "reference_audio": "ref.wav",
                "setlist": setlist,
                "clips": clips,
            }
        )
    )
    return path


def newer(path: Path, seconds: float = 100) -> None:
    stat = path.stat()
    os.utime(path, (stat.st_atime + seconds, stat.st_mtime + seconds))


def kinds(stubs: Stubs) -> list[str]:
    return [c[0] for c in stubs.calls]


def test_setlist_starts_reach_the_music_step_and_a_broken_clip_is_skipped(
    stubs: Stubs, event_json: Path, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    out = tmp_path / "out"
    assert run.main([str(event_json), str(out), "--count", "2"]) == 0
    assert ("music", [0.0, 100.0]) in stubs.calls
    assert ("moments", ["a", "b"]) in stubs.calls  # the broken clip is left out
    assert "clip bad skipped: cannot decode" in capsys.readouterr().err
    assert sorted(p.name for p in out.glob("video_*.mp4")) == [
        "video_1.mp4",
        "video_2.mp4",
    ]
    assert (
        (out / "plan_2.json").is_file()
        and (out / "music.json").is_file()
        and (out / "scores" / "a.json").is_file()
    )


def test_second_run_reuses_music_proxies_and_scores(
    stubs: Stubs, event_json: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    run.main([str(event_json), str(out)])
    stubs.calls.clear()
    run.main([str(event_json), str(out)])
    assert (
        "music" not in kinds(stubs)
        and "scores" not in kinds(stubs)
        and "proxy" not in kinds(stubs)
    )


def test_changed_inputs_recompute_only_what_depends_on_them(
    stubs: Stubs, event_json: Path, tmp_path: Path
) -> None:
    out, base = tmp_path / "out", event_json.parent
    run.main([str(event_json), str(out)])

    stubs.calls.clear()
    newer(event_json)  # the setlist may have changed
    run.main([str(event_json), str(out)])
    assert kinds(stubs).count("music") == 1 and "scores" not in kinds(stubs)

    stubs.calls.clear()
    newer(
        base / "clips" / "a.mp4", 1000
    )  # a re-uploaded original: new proxy, then new scores
    run.main([str(event_json), str(out)])
    assert (
        ("proxy", "a.mp4") in stubs.calls
        and ("scores", "a") in stubs.calls
        and ("scores", "b") not in stubs.calls
    )


def test_old_plans_and_videos_never_mix_with_a_new_run(
    stubs: Stubs, event_json: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    run.main([str(event_json), str(out), "--count", "2"])
    stubs.moments = 1  # fewer videos this time
    stubs.failing_videos = {1}  # and the one that is left fails to render
    assert run.main([str(event_json), str(out), "--count", "2"]) == 1
    assert not list(out.glob("video_*.mp4")) and not list(out.glob("plan_2.json"))
    assert (
        out / "plan_1.json"
    ).is_file()  # the plan of the failed video is still useful
