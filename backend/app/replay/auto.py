"""Keeps an event's replay up to date as clips arrive, so nobody has to press anything.

When a clip finishes processing, a timer starts for its event. A clip that arrives
before it runs out restarts it, so a fan sending five clips in a row, or a crowd
sending hundreds, makes one run once things go quiet. A run syncs the event's clips and
names any songs not named yet (footage that already has songs is not asked about
again, so a run costs recognition requests only for what is new).

SETTOSOCIAL_AUTO_REPLAY=0 turns it off; SETTOSOCIAL_AUTO_REPLAY_DELAY_S sets the wait.
"""

import logging
import os
import threading
from collections.abc import Callable
from pathlib import Path

from app.replay import recognize
from app.replay.build import NothingToBuild, build_replay
from app.replay.recognize import RecognizerError
from app.sync.report import run_event_sync

log = logging.getLogger(__name__)
DEFAULT_DELAY_S = 120.0
RETRY_S = 30.0  # when someone is already syncing or making the lineup by hand


class AutoReplay:
    def __init__(
        self,
        root: Path,
        delay_s: float = DEFAULT_DELAY_S,
        busy: Callable[[int], bool] = lambda event_id: False,
        retry_s: float = RETRY_S,
    ) -> None:
        self.root, self.delay_s, self.busy, self.retry_s = root, delay_s, busy, retry_s
        self._timers: dict[int, threading.Timer] = {}
        self._lock = threading.Lock()
        self._run = threading.Lock()  # one run at a time: they are heavy
        self._stopped = False

    @classmethod
    def from_env(cls, root: Path, **kwargs) -> "AutoReplay | None":
        if os.environ.get("SETTOSOCIAL_AUTO_REPLAY", "1").strip().lower() in {
            "0",
            "false",
            "off",
            "no",
        }:
            return None
        try:
            delay = float(os.environ.get("SETTOSOCIAL_AUTO_REPLAY_DELAY_S", ""))
        except ValueError:
            delay = DEFAULT_DELAY_S
        return cls(root, max(delay, 0.0), **kwargs)

    def clip_ready(self, event_id: int) -> None:
        """A clip of this event is ready to be synced."""
        self._schedule(event_id, self.delay_s)

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            for timer in self._timers.values():
                timer.cancel()
            self._timers.clear()

    def _schedule(self, event_id: int, wait: float) -> None:
        with self._lock:
            if self._stopped:
                return
            if old := self._timers.get(event_id):
                old.cancel()
            timer = threading.Timer(wait, self._fire, [event_id])
            timer.daemon = True
            self._timers[event_id] = timer
            timer.start()

    def _fire(self, event_id: int) -> None:
        with self._lock:
            self._timers.pop(event_id, None)
        if self.busy(event_id):
            return self._schedule(event_id, self.retry_s)
        with self._run:
            try:
                run_event_sync(self.root, event_id)
                build_replay(self.root, event_id, recognize.from_env())
                log.info("Replay of event %s brought up to date", event_id)
            except (NothingToBuild, RecognizerError) as e:
                log.warning("Replay of event %s not updated: %s", event_id, e)
            except Exception:
                log.exception("Updating the replay of event %s failed", event_id)
