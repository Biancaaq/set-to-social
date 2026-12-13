from app.sync.report import _started_at


def clip(cid: str, offset: float) -> dict:
    return {"id": cid, "offset": offset}


def test_a_group_starts_when_its_clips_say_it_did() -> None:
    members = [clip("a", 0.0), clip("b", 20.0)]

    # b began 20 s into the group, so the group began 20 s before b's own clock time.
    assert _started_at(members, {"a": 1000.0, "b": 1020.0}) == 1000.0


def test_one_phone_with_a_wrong_clock_does_not_decide() -> None:
    members = [clip("a", 0.0), clip("b", 10.0), clip("c", 20.0)]
    times = {"a": 1000.0, "b": 1010.0, "c": 99999.0}

    # The middle of 1000, 1000 and 99979 is 1000: the stray clock is outvoted.
    assert _started_at(members, times) == 1000.0


def test_a_group_with_no_recording_times_has_no_start() -> None:
    assert _started_at([clip("a", 0.0)], {}) is None
