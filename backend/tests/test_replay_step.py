"""The worker names the concert's songs by itself, after sync, and again only when
what it was made from changes."""

from tests.test_queue import Pipeline, sql, two_clips


def replaying(pipeline: Pipeline) -> list[int]:
    ran: list[int] = []

    def run_replay(root, event_id, recognizer, progress) -> int:
        ran.append(event_id)
        return 0

    pipeline.worker.run_replay = run_replay
    return ran


def test_the_songs_are_named_after_sync_without_being_asked(staff) -> None:
    two_clips(staff, sound=True)
    pipeline = Pipeline()
    ran = replaying(pipeline)

    pipeline.work()

    assert pipeline.synced == 1 and ran == [1]


def test_nothing_is_named_again_when_nothing_changed(staff) -> None:
    two_clips(staff, sound=True)
    pipeline = Pipeline()
    ran = replaying(pipeline)
    pipeline.work()

    pipeline.work()

    assert ran == [1]


def test_hiding_a_clip_names_the_songs_again_but_does_not_sync_again(staff) -> None:
    two_clips(staff, sound=True)
    pipeline = Pipeline()
    ran = replaying(pipeline)
    pipeline.work()

    sql("UPDATE clips SET replay_hidden = 1 WHERE id = 'c1'")
    pipeline.work()

    assert pipeline.synced == 1 and ran == [1, 1]


def test_an_event_sync_has_not_placed_is_not_a_failure(staff) -> None:
    from app.replay.build import NothingToBuild

    two_clips(staff, sound=True)
    pipeline = Pipeline()

    def nothing(root, event_id, recognizer, progress) -> int:
        raise NothingToBuild("no clips placed")

    pipeline.worker.run_replay = nothing
    pipeline.work()

    state = sql("SELECT status FROM preparations WHERE step = 'replay'")[0]["status"]
    assert state == "done"
