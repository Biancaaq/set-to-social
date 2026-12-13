from app.replay.groups import group_key, replay_groups
from app.sync.network import NO_OVERLAP, NetworkResult, Placement
from app.sync.report import build_report

ALONE = "ab" * 16


def report(*unsynced: dict) -> dict:
    return {"groups": [], "unsynced": list(unsynced)}


def lone(clip_id: str = ALONE, **extra) -> dict:
    return {
        "id": clip_id,
        "name": "a.mp4",
        "duration": 30.0,
        "reason": NO_OVERLAP,
        "alone": True,
        **extra,
    }


def test_a_clip_nothing_matched_is_a_group_of_its_own() -> None:
    groups = replay_groups(report(lone(started_at=500.0)))

    solo = groups[0]
    assert solo["id"] >= 1_000_000
    assert solo["started_at"] == 500.0
    assert solo["duration"] == 30.0
    assert [(c["id"], c["offset"], c["rate"]) for c in solo["clips"]] == [
        (ALONE, 0.0, 1.0)
    ]


def test_a_clip_sync_turned_down_for_other_reasons_stays_out() -> None:
    doubtful = {
        "id": ALONE,
        "name": "a",
        "duration": 30.0,
        "reason": "unsure",
        "alone": False,
    }

    assert replay_groups(report(doubtful)) == []
    # Results saved before the flag existed have no "alone" either.
    assert replay_groups(report({"id": ALONE, "name": "a", "duration": 30.0})) == []


def test_a_solo_group_keeps_its_id_when_other_clips_come_and_go() -> None:
    other = lone("cd" * 16)

    first = {g["id"] for g in replay_groups(report(lone()))}
    second = {g["id"] for g in replay_groups(report(other, lone()))}

    assert first <= second


def test_sync_says_which_clips_were_alone_and_when_they_were_filmed() -> None:
    clips = [
        {"id": "a", "name": "a.mp4", "duration": 10.0},
        {"id": "b", "name": "b.mp4", "duration": 10.0},
    ]
    result = NetworkResult(
        {
            "a": Placement("a", "unsynced", reason=NO_OVERLAP),
            "b": Placement("b", "unsynced", reason="the links disagree"),
        },
        [],
        {},
        [],
    )

    unsynced = {
        u["id"]: u for u in build_report(clips, result, {"a": 42.0})["unsynced"]
    }

    assert unsynced["a"]["alone"] is True and unsynced["a"]["started_at"] == 42.0
    assert unsynced["b"]["alone"] is False and unsynced["b"]["started_at"] is None


def synced(*ids: str) -> dict:
    return {
        "id": 3,
        "duration": 40.0,
        "clips": [{"id": i, "offset": 0.0, "duration": 40.0} for i in ids],
    }


def test_a_group_is_named_by_its_clips_not_by_its_number() -> None:
    first, renumbered = synced("a", "b"), {**synced("b", "a"), "id": 7}

    assert group_key(first) == group_key(renumbered)
    assert group_key(first) != group_key(synced("a", "b", "c"))


def test_hidden_clips_are_left_out_and_an_emptied_group_is_dropped() -> None:
    data = {"groups": [synced("a", "b"), {**synced("c"), "id": 4}], "unsynced": []}

    groups = replay_groups(data, hidden={"b", "c"})

    assert [(g["id"], [c["id"] for c in g["clips"]]) for g in groups] == [(3, ["a"])]
    assert groups[0]["key"] == group_key(synced("a"))
