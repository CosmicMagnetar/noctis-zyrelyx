"""The shared board: every handoff in a run is recorded here as an event.

The manager and workers never pass work to each other directly; they post to
the board. That gives one ordered log of the run that can be printed live,
saved as JSON, and later shown in a UI.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable


@dataclass
class Event:
    seq: int
    at: float
    actor: str
    kind: str  # goal, plan, assign, result, review, revise, final, error
    task_id: str | None
    text: str
    data: dict = field(default_factory=dict)


class Board:
    def __init__(self):
        self.events: list[Event] = []
        self._lock = threading.Lock()
        self._listeners: list[Callable[[Event], None]] = []

    def subscribe(self, fn: Callable[[Event], None]) -> None:
        self._listeners.append(fn)

    def post(self, actor: str, kind: str, text: str, task_id: str | None = None, **data) -> Event:
        with self._lock:
            ev = Event(len(self.events) + 1, time.time(), actor, kind, task_id, text, data)
            self.events.append(ev)
            # Listeners run under the lock so live output keeps board order.
            for fn in self._listeners:
                fn(ev)
        return ev

    def for_task(self, task_id: str) -> list[Event]:
        return [e for e in self.events if e.task_id == task_id]

    def to_json(self) -> str:
        return json.dumps([asdict(e) for e in self.events], indent=2)
