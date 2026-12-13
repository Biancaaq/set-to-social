import threading
from pathlib import Path

import pytest

from app.replay import auto
from app.replay.auto import AutoReplay
from app.replay.build import NothingToBuild


class Spy:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.runs: list[tuple[str, int]] = []
        self.done = threading.Event()
        monkeypatch.setattr(
            auto, "run_event_sync", lambda root, e: self.runs.append(("sync", e))
        )

        def build(root, e, recognizer):
            self.runs.append(("build", e))
            self.done.set()

        monkeypatch.setattr(auto, "build_replay", build)
        monkeypatch.setattr(auto.recognize, "from_env", lambda: None)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> Spy:
    return Spy(monkeypatch)


def test_clips_arriving_together_make_one_run(tmp_path: Path, spy: Spy) -> None:
    replay = AutoReplay(tmp_path, delay_s=0.15)

    for _ in range(5):
        replay.clip_ready(1)  # a batch of uploads, each restarting the wait
    assert spy.done.wait(3)

    assert spy.runs == [("sync", 1), ("build", 1)]
    replay.stop()


def test_each_event_is_updated_on_its_own(tmp_path: Path, spy: Spy) -> None:
    replay = AutoReplay(tmp_path, delay_s=0.05)

    replay.clip_ready(1)
    replay.clip_ready(2)
    for _ in range(100):
        if len(spy.runs) == 4:
            break
        threading.Event().wait(0.05)

    assert sorted(spy.runs) == [("build", 1), ("build", 2), ("sync", 1), ("sync", 2)]
    replay.stop()


def test_it_waits_while_staff_is_already_running_things(
    tmp_path: Path, spy: Spy
) -> None:
    busy = [True]
    replay = AutoReplay(
        tmp_path, delay_s=0.05, retry_s=0.05, busy=lambda event_id: busy[0]
    )

    replay.clip_ready(1)
    threading.Event().wait(0.3)
    assert spy.runs == []  # held back

    busy[0] = False
    assert spy.done.wait(3)
    replay.stop()


def test_a_failed_run_does_not_stop_later_ones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    done = threading.Event()

    def sync(root, event_id):
        calls.append(event_id)
        if len(calls) == 1:
            raise RuntimeError("audio missing")
        done.set()

    monkeypatch.setattr(auto, "run_event_sync", sync)
    monkeypatch.setattr(auto, "build_replay", lambda *a, **k: None)
    monkeypatch.setattr(auto.recognize, "from_env", lambda: None)
    replay = AutoReplay(tmp_path, delay_s=0.02)

    replay.clip_ready(1)
    threading.Event().wait(0.3)
    replay.clip_ready(1)

    assert done.wait(3)
    replay.stop()


def test_nothing_to_replay_is_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran = threading.Event()
    monkeypatch.setattr(auto, "run_event_sync", lambda root, e: None)

    def build(*args, **kwargs):
        ran.set()
        raise NothingToBuild("nothing")

    monkeypatch.setattr(auto, "build_replay", build)
    monkeypatch.setattr(auto.recognize, "from_env", lambda: None)
    replay = AutoReplay(tmp_path, delay_s=0.02)

    replay.clip_ready(1)

    assert ran.wait(3)
    replay.stop()


@pytest.mark.parametrize("value", ["0", "off", "False"])
def test_it_can_be_turned_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("SETTOSOCIAL_AUTO_REPLAY", value)

    assert AutoReplay.from_env(tmp_path) is None


def test_the_wait_can_be_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SETTOSOCIAL_AUTO_REPLAY", raising=False)
    monkeypatch.setenv("SETTOSOCIAL_AUTO_REPLAY_DELAY_S", "7")

    assert AutoReplay.from_env(tmp_path).delay_s == 7.0
    monkeypatch.setenv("SETTOSOCIAL_AUTO_REPLAY_DELAY_S", "soon")
    assert AutoReplay.from_env(tmp_path).delay_s == auto.DEFAULT_DELAY_S


def test_the_api_wires_finished_clips_to_the_replay_update(client) -> None:
    state = client.app.state

    assert state.auto_replay is not None
    assert state.worker.on_clip_ready == state.auto_replay.clip_ready


def test_staff_running_sync_or_the_lineup_holds_the_update_back(client) -> None:
    from types import SimpleNamespace

    from app.main import _staff_busy

    assert _staff_busy(client.app, 1) is False
    # The app is shared by all tests, so what is set here is taken away again.
    client.app.state.__dict__["sync_jobs"] = {1: SimpleNamespace(running=True)}
    try:
        assert _staff_busy(client.app, 1) is True
        assert _staff_busy(client.app, 2) is False
    finally:
        client.app.state.__dict__.pop("sync_jobs", None)
