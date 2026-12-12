import itertools
import time

import pytest

from app.pipeline.models import Moment
from app.pipeline.planner import SURPLUS_PER_SLOT, build_plan, segments_from_picks
from tests.builders import GOOD, make_analysis, make_clip, make_event, make_music, song

MOMENT = {
    "start": 8.0,
    "end": 32.0,
    "score": 1.0,
    "contributors": [],
}  # 12 bars of 2 s at 120 BPM


def moment(mood="energetic", drop=None, **kw):
    return Moment(**{**MOMENT, "mood": mood, "drop": drop, **kw})


def cameras(n=5, start=0.0, end=60.0, **scores):
    return [make_clip(f"c{i}", f"p{i}", start, end, handle=f"h{i}") for i in range(n)]


def plan(clips, music=None, m=None, setlist=(), analyses=None, hashtag="#sunset"):
    event = make_event(clips, setlist=setlist, hashtag=hashtag)
    analyses = analyses or {c.id: make_analysis(c) for c in clips}
    return build_plan(event, music or make_music(), analyses, m or moment()), event


def covers(clip, a, b):
    return clip.timeline_start <= a + 1e-6 and b <= clip.timeline_end + 1e-6


def check_invariants(result, event, music):
    segs = result.segments
    clips = {c.id: c for c in event.clips}
    assert segs[0].start == result.moment.start
    assert segs[-1].end == result.moment.end
    for a, b in itertools.pairwise(segs):
        assert a.end == b.start
    for s in segs:
        assert s.start in music.beats and s.end in music.beats
        assert s.end > s.start
        assert clips[s.clip_id].confidence >= 0.6
        assert covers(clips[s.clip_id], s.start, s.end)
    assert segs[0].transition.kind == "cut" and segs[0].transition.duration == 0
    for prev, s in itertools.pairwise(segs):
        half = s.transition.duration / 2
        assert covers(clips[prev.clip_id], prev.start, s.start + half)
        assert covers(clips[s.clip_id], s.start - half, s.end)
        assert (
            s.transition.duration
            <= 0.5 * min(prev.end - prev.start, s.end - s.start) + 1e-9
        )


def test_invariants_energetic():
    result, event = plan(cameras())
    check_invariants(result, event, make_music())
    lengths = {round(s.end - s.start, 6) for s in result.segments}
    assert lengths <= {1.0, 2.0}  # 2 or 4 beats of 0.5 s


def test_energetic_cuts_every_four_beats_with_hard_cuts():
    music = make_music(energy=0.3)
    result, _ = plan(cameras(), music)
    assert all(round(s.end - s.start, 6) == 2.0 for s in result.segments)
    assert all(s.transition.kind == "cut" for s in result.segments)


def lengths(result):
    return [round(s.end - s.start, 6) for s in result.segments]


def test_high_energy_cuts_faster_but_only_for_four_bars_at_a_time():
    result, _ = plan(cameras(), make_music(energy=0.95))
    runs, run = [], 0.0
    for length in lengths(result):
        if length == 1.0:
            run += length
        else:
            runs.append(run)
            run = 0.0
    runs.append(run)
    assert 1.0 in lengths(result)
    assert max(runs) <= 8.0 + 1e-6  # 4 bars of 2 s
    # after a full run come 4 bars (8 s) of 4-beat cuts
    ls = lengths(result)
    end = next(i for i in range(len(ls)) if sum(ls[: i + 1]) >= 8.0)
    assert sum(ls[end + 1 : end + 5]) == pytest.approx(8.0)
    assert set(ls[end + 1 : end + 5]) == {2.0}


def test_fast_cuts_need_four_people_with_usable_footage():
    result, _ = plan(cameras(3), make_music(energy=0.95))
    assert set(lengths(result)) == {2.0}
    clips = cameras(5)
    dark = {**GOOD, "exposure": 0.0}
    analyses = {
        c.id: make_analysis(c, dark if c.id in ("c3", "c4") else None) for c in clips
    }
    result, _ = plan(clips, make_music(energy=0.95), analyses=analyses)
    assert set(lengths(result)) == {2.0}  # only 3 people can be used


def test_pre_drop_bar_and_held_shot_survive_the_pacing_rules():
    music = make_music(drops=[8], energy=0.95)
    result, _ = plan(cameras(5), music, moment(drop=16.0))
    by_start = {s.start: round(s.end - s.start, 6) for s in result.segments}
    assert by_start[14.0] == 1.0 and by_start[15.0] == 1.0
    assert by_start[16.0] == 2.0


def test_good_camera_beats_a_bad_one_even_after_its_own_use():
    clips = [make_clip("good", "p1", 0, 60), make_clip("black", "p2", 0, 60)]
    dark = {**GOOD, "exposure": 0.0}
    analyses = {"good": make_analysis(clips[0]), "black": make_analysis(clips[1], dark)}
    result, _ = plan(clips, make_music(energy=0.3), analyses=analyses)
    assert {s.clip_id for s in result.segments} == {"good"}


def test_violent_shaking_is_a_soft_penalty():
    from app.pipeline.planner import window_value

    steady, _ = window_value(GOOD, "energetic")
    handheld, _ = window_value({**GOOD, "stability": 0.16}, "energetic")
    shaky, critical = window_value({**GOOD, "stability": 0.03}, "energetic")
    assert handheld == pytest.approx(
        window_value({**GOOD, "stability": 0.16}, "energetic")[0]
    )
    assert handheld > shaky * 1.1 and shaky > 0 and not critical
    assert steady > handheld
    # handheld is the same as if there were no penalty: only the weight of stability matters
    plain = sum(w * 0.8 for w in (2, 2, 2, 3, 3)) + 1 * 0.16
    assert handheld == pytest.approx(plain / 13)


def test_shaky_camera_only_used_when_little_else_is_available():
    clips = cameras(5)
    analyses = {
        c.id: make_analysis(c, {**GOOD, "stability": 0.03} if c.id == "c0" else None)
        for c in clips
    }
    result, _ = plan(clips, make_music(energy=0.3), analyses=analyses)
    assert "c0" not in {s.clip_id for s in result.segments}
    few = clips[:2]
    result, _ = plan(
        few, make_music(energy=0.3), analyses={c.id: analyses[c.id] for c in few}
    )
    assert "c0" in {s.clip_id for s in result.segments}


def test_drop_transitions_take_flash_zoom_whip_in_turn():
    music = make_music(drops=[2, 6, 10, 14], energy=0.3)
    result, _ = plan(cameras(5), music, moment(start=0.0, end=40.0, drop=None))
    kinds = [
        s.transition.kind
        for s in result.segments
        if s.start in {d.time for d in music.drops}
    ]
    assert kinds == ["flash", "zoom", "whip", "flash"]


def test_calm_mood_is_honored():
    music = make_music(energy=0.95)  # loud, but the moment says calm
    result, event = plan(cameras(), music, moment("calm"))
    check_invariants(result, event, music)
    assert all(round(s.end - s.start, 6) == 4.0 for s in result.segments)
    assert all(s.transition.kind == "crossfade" for s in result.segments[1:])
    assert all(s.transition.duration > 0 for s in result.segments[1:])


def test_drop_is_a_cut_with_fast_cuts_before_and_a_held_shot_after():
    music = make_music(drops=[8], energy=0.3)  # bar 8 = 16 s
    result, event = plan(cameras(), music, moment(drop=16.0))
    check_invariants(result, event, music)
    starts = [s.start for s in result.segments]
    assert 16.0 in starts
    before = [s for s in result.segments if 14.0 <= s.start < 16.0]
    assert all(round(s.end - s.start, 6) == 1.0 for s in before) and len(before) == 2
    at_drop = next(s for s in result.segments if s.start == 16.0)
    assert round(at_drop.end - at_drop.start, 6) == 2.0
    assert at_drop.transition.kind in ("flash", "zoom", "whip")
    assert at_drop.transition.duration > 0


def test_drop_from_the_music_is_used_even_if_the_moment_forgets_it():
    music = make_music(drops=[8], energy=0.3)
    result, _ = plan(cameras(), music, moment(drop=None))
    assert 16.0 in [s.start for s in result.segments]


def test_calm_drop_gets_no_special_transition():
    music = make_music(drops=[8])
    result, _ = plan(cameras(), music, moment("calm", drop=16.0))
    assert 16.0 in [s.start for s in result.segments]
    assert {s.transition.kind for s in result.segments[1:]} == {"crossfade"}


def test_never_the_same_camera_twice_in_a_row():
    result, _ = plan(cameras(2))
    ids = [s.clip_id for s in result.segments]
    assert all(a != b for a, b in itertools.pairwise(ids))


def test_at_least_three_people_when_available():
    result, _ = plan(cameras(5))
    assert len({s.contributor for s in result.segments}) >= 3


def test_better_clips_are_preferred():
    clips = cameras(8)
    analyses = {
        c.id: make_analysis(c, {n: 0.2 if c.id == "c0" else 0.8 for n in GOOD})
        for c in clips
    }
    result, _ = plan(clips, make_music(energy=0.3), analyses=analyses)
    assert "c0" not in {s.clip_id for s in result.segments}


def test_black_or_blurred_window_disqualifies_when_alternatives_exist():
    clips = cameras(3)

    def dark(i):
        return {**GOOD, "exposure": 0.02} if 20 <= i < 24 else GOOD

    analyses = {
        c.id: make_analysis(c, per_window=dark if c.id == "c1" else None) for c in clips
    }
    result, _ = plan(clips, analyses=analyses)
    for s in result.segments:
        if s.clip_id == "c1":
            assert s.end <= 20 or s.start >= 24


def test_bad_clip_is_still_used_when_it_is_the_only_one_covering():
    clips = [make_clip("a", "p1", 0, 60), make_clip("b", "p2", 10, 20)]
    dark = {**GOOD, "exposure": 0.0}
    analyses = {"a": make_analysis(clips[0], dark), "b": make_analysis(clips[1])}
    result, event = plan(clips, analyses=analyses)
    check_invariants(result, event, make_music())


def test_untrusted_clip_is_never_used():
    clips = cameras(3) + [make_clip("bad", "px", 0, 60, confidence=0.5)]
    analyses = {
        c.id: make_analysis(c, {n: 1.0 for n in GOOD} if c.id == "bad" else None)
        for c in clips
    }
    result, _ = plan(clips, analyses=analyses)
    assert "bad" not in {s.clip_id for s in result.segments}


def test_windows_with_missing_or_unknown_scorers():
    clips = cameras(3)

    def patchy(i):
        return [
            {"sharpness": 0.9},
            {},
            {"mystery": 1.0},
            {"movement": 0.8, "light_show": 0.9},
        ][i % 4]

    analyses = {c.id: make_analysis(c, per_window=patchy) for c in clips}
    result, event = plan(clips, analyses=analyses)
    check_invariants(result, event, make_music())
    assert all(0 <= s.score <= 1 for s in result.segments)
    calm, _ = plan(
        clips, analyses=analyses, m=moment("calm")
    )  # movement has weight 0 when calm
    assert all(0 <= s.score <= 1 for s in calm.segments)


def test_one_camera_covering_a_slot_is_reused_not_a_crash():
    clips = [make_clip("a", "p1", 0, 60), make_clip("b", "p2", 8, 20)]
    result, event = plan(clips)
    check_invariants(result, event, make_music())
    assert result.segments[-1].clip_id == "a"


def test_single_camera_merges_into_one_segment_without_drop():
    clips = [make_clip("a", "p1", 0, 60)]
    result, _ = plan(clips, make_music(energy=0.3))
    assert len(result.segments) == 1
    assert (result.segments[0].start, result.segments[0].end) == (8.0, 32.0)


def test_single_camera_keeps_the_drop_as_a_cut():
    clips = [make_clip("a", "p1", 0, 60)]
    music = make_music(drops=[8], energy=0.3)
    result, _ = plan(clips, music, moment(drop=16.0))
    assert 16.0 in [s.start for s in result.segments]


def test_transition_needs_footage_from_both_clips():
    # clip a ends exactly at the 12 s cut: no room for a crossfade there
    clips = [
        make_clip("a", "p1", 0, 12),
        make_clip("b", "p2", 12, 60),
        make_clip("c", "p3", 0, 60),
    ]
    music = make_music(energy=0.5)
    result, event = plan(clips, music, moment("calm"))
    check_invariants(result, event, music)


def test_transition_downgraded_to_cut_when_no_clip_has_the_handle():
    clips = [make_clip("a", "p1", 0, 16), make_clip("b", "p2", 16, 60)]
    result, event = plan(clips, make_music(), moment("calm"))
    check_invariants(result, event, make_music())
    boundary = next(s for s in result.segments if s.start == 16.0)
    assert boundary.transition.kind == "cut" and boundary.transition.duration == 0


def test_nothing_covers_raises():
    clips = [make_clip("a", "p1", 40, 60)]
    with pytest.raises(ValueError, match="no camera covers"):
        plan(clips)


def test_no_trusted_clips_raises():
    clips = [make_clip("a", "p1", 0, 60, confidence=0.1)]
    with pytest.raises(ValueError, match="confidence"):
        plan(clips)


def test_clip_coverage_uses_nudge_and_rate():
    # b starts at 0 but is nudged +20 s, so it covers 20-60 s; a covers only the first half
    clips = [make_clip("a", "p1", 0, 24), make_clip("b", "p2", 0, 40, nudge=20.0)]
    result, event = plan(clips)
    check_invariants(result, event, make_music())
    assert all(s.clip_id != "b" or s.start >= 20 for s in result.segments)


def test_crop_and_reasons_come_from_the_windows():
    clips = cameras(2)
    analyses = {
        c.id: make_analysis(
            c, crop_x=0.3 if c.id == "c0" else 0.7, reason="steady camera"
        )
        for c in clips
    }
    result, _ = plan(clips, analyses=analyses)
    for s in result.segments:
        assert s.crop_x == pytest.approx(0.3 if s.clip_id == "c0" else 0.7)
        assert 1 <= len(s.reasons) <= 3
        assert all(r.startswith("steady camera") for r in s.reasons)


def test_caption_credits_and_hashtag():
    clips = [
        make_clip("a", "p1", 0, 60, handle="@anna"),
        make_clip("b", "me@example.com", 0, 60),
        make_clip("c", "p3", 0, 60, handle="ben"),
        make_clip("d", "p4", 0, 60),
    ]
    setlist = [song("The Band", "Sunrise", 0)]
    result, _ = plan(clips, setlist=setlist, hashtag="sunset")
    lines = result.caption.splitlines()
    assert lines[0] == "Sunrise by The Band"
    assert lines[-1] == "#sunset"
    assert "@anna" in lines[1] and "@ben" in lines[1]
    assert "example.com" not in result.caption and "p4" not in result.caption
    assert "other fan" in lines[1]
    order = [s.contributor for s in result.segments]
    first = {c: order.index(c) for c in set(order)}
    assert lines[1].index("@anna") < lines[1].index("@ben") or first["p1"] > first["p3"]


def test_caption_without_handles_or_song():
    clips = [make_clip("a", "p1", 0, 60), make_clip("b", "p2", 0, 60)]
    result, _ = plan(clips, hashtag="#x")
    assert result.caption == "Filmed by 2 fans\n#x"
    one = [make_clip("a", "p1", 0, 60)]
    assert plan(one, hashtag="#x")[0].caption == "Filmed by 1 fan\n#x"


def test_deterministic():
    clips = cameras(6)
    first, _ = plan(clips, make_music(drops=[8]), moment(drop=16.0))
    second, _ = plan(clips, make_music(drops=[8]), moment(drop=16.0))
    assert first == second


def test_planning_is_fast():
    clips = [make_clip(f"c{i}", f"p{i % 8}", 0, 120) for i in range(16)]
    music = make_music(bars=60, drops=[8], energy=0.95)
    start = time.perf_counter()
    plan(clips, music, moment(end=38.0, drop=16.0))
    assert time.perf_counter() - start < 2.0


def by_slot(result):
    slots: dict[int, list] = {}
    for c in result.candidates:
        slots.setdefault(c.slot, []).append(c)
    return [slots[k] for k in sorted(slots)]


def test_surplus_offers_several_cameras_per_slot():
    clips = cameras(5)
    result, _ = plan(clips)
    slots = by_slot(result)
    assert [c[0].slot for c in slots] == list(range(len(slots)))
    for k, options in enumerate(slots):
        assert len(options) == SURPLUS_PER_SLOT  # five cameras cover every slot
        assert len({c.clip_id for c in options}) == len(options)
        assert options[0].suggested and not any(c.suggested for c in options[1:])
        assert [c.score for c in options[1:]] == sorted(
            (c.score for c in options[1:]), reverse=True
        )
        first = options[0]
        assert all((c.start, c.end) == (first.start, first.end) for c in options)
        assert all(
            covers(next(x for x in clips if x.id == c.clip_id), c.start, c.end)
            for c in options
        )
    # the slots tile the moment, and more segments are offered than the edit needs
    assert slots[0][0].start == result.moment.start
    assert slots[-1][0].end == result.moment.end
    assert len(result.candidates) > len(slots)


def test_surplus_degrades_with_little_footage():
    one, _ = plan(cameras(1))
    assert all(len(options) == 1 for options in by_slot(one))
    two, _ = plan(cameras(2))
    assert {len(options) for options in by_slot(two)} == {2}
    # a camera that covers only part of the moment is offered only where it covers
    clips = [
        make_clip("a", "pa", 0.0, 60.0),
        make_clip("b", "pb", 0.0, 60.0),
        make_clip("late", "pl", 20.0, 60.0),
    ]
    result, _ = plan(clips)
    counts = {c.slot: 0 for c in result.candidates}
    for c in result.candidates:
        counts[c.slot] += c.clip_id == "late"
    assert 0 < sum(counts.values()) < len(counts)
    assert all(c.start >= 20.0 for c in result.candidates if c.clip_id == "late")


def test_surplus_can_be_turned_down():
    event = make_event(cameras(5))
    analyses = {c.id: make_analysis(c) for c in event.clips}
    result = build_plan(event, make_music(), analyses, moment(), surplus=1)
    assert all(len(options) == 1 for options in by_slot(result))


def test_bad_cameras_are_not_offered_while_others_cover():
    clips = cameras(4)
    analyses = {c.id: make_analysis(c) for c in clips}
    analyses["c0"] = make_analysis(clips[0], scores={**GOOD, "exposure": 0.0})
    result = build_plan(make_event(clips), make_music(), analyses, moment())
    assert "c0" not in {c.clip_id for c in result.candidates}


def test_automatic_picks_rebuild_the_automatic_plan():
    result, _ = plan(cameras(5), make_music(drops=[6]), moment(drop=12.0))
    picks = [options[0] for options in by_slot(result)]
    rebuilt = segments_from_picks(picks)
    assert [(s.clip_id, s.start, s.end, s.transition) for s in rebuilt] == [
        (s.clip_id, s.start, s.end, s.transition) for s in result.segments
    ]


def test_other_picks_keep_the_cuts_and_coverage():
    music = make_music(drops=[6])
    result, event = plan(cameras(5), music, moment(drop=12.0))
    for choose in (lambda o: o[-1], lambda o: o[min(1, len(o) - 1)]):
        segments = segments_from_picks([choose(o) for o in by_slot(result)])
        check_invariants(result.model_copy(update={"segments": segments}), event, music)
        assert segments[0].start == result.moment.start


def test_the_same_camera_in_neighbor_slots_is_merged_except_at_a_drop():
    result, _ = plan(cameras(5), make_music(drops=[6]), moment(drop=12.0))
    slots = by_slot(result)
    same = [next(c for c in o if c.clip_id == "c0") for o in slots]
    segments = segments_from_picks(same)
    drops = [s.start for s in segments[1:]]
    assert all(s.clip_id == "c0" for s in segments)
    assert 12.0 in drops  # the drop stays a cut, nothing else does
    assert len(segments) == 1 + sum(c.is_drop for c in same[1:])


def test_picks_need_every_slot():
    result, _ = plan(cameras(3))
    picks = [options[0] for options in by_slot(result)]
    with pytest.raises(ValueError, match="every slot"):
        segments_from_picks(picks[1:])
    with pytest.raises(ValueError, match="every slot"):
        segments_from_picks([picks[0], *picks[2:]])
