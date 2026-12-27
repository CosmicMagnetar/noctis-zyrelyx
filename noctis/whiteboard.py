"""The shared whiteboard.

Every agent in a run (the manager and each harness) sees the same board. The
manager posts tasks on it, harnesses claim them, post notes while they work,
and post their result. The board is saved to a JSON file after every change,
so a harness running in its own terminal can read it, a UI can poll it, and
`python -m noctis board show` prints it.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Callable


@dataclass
class Task:
    id: str
    title: str
    instructions: str
    assignee: str
    status: str = "open"  # open, claimed, done, failed, sent_back
    result: str = ""
    rounds: int = 0


@dataclass
class Entry:
    seq: int
    at: float
    actor: str
    kind: str  # goal, plan, assign, claim, note, result, review, sent_back, throttle, final, error, message
    task_id: str | None
    text: str
    data: dict = field(default_factory=dict)


class Whiteboard:
    def __init__(self, path: str | None = None):
        self.path = path
        self.goal = ""
        self.harnesses: list[dict] = []  # roster: name, skills, model
        self.cpu: float | None = None
        self.tasks: dict[str, Task] = {}
        self.entries: list[Entry] = []
        self._lock = threading.RLock()
        self._listeners: list[Callable[[Entry], None]] = []

    # --- reading and writing -------------------------------------------------
    def subscribe(self, fn: Callable[[Entry], None]) -> None:
        self._listeners.append(fn)

    def post(self, actor: str, kind: str, text: str, task_id: str | None = None, **data) -> Entry:
        with self._lock:
            e = Entry(len(self.entries) + 1, time.time(), actor, kind, task_id, text, data)
            self.entries.append(e)
            for fn in self._listeners:  # under the lock so live output keeps board order
                fn(e)
            self._save()
        return e

    def add_task(self, task: Task) -> None:
        with self._lock:
            self.tasks[task.id] = task
            self._save()

    def update(self, task_id: str, **changes) -> Task:
        with self._lock:
            t = self.tasks[task_id]
            for k, v in changes.items():
                setattr(t, k, v)
            self._save()
            return t

    def message(self, sender: str, to: str, text: str) -> Entry:
        """One agent tells another something through the board."""
        return self.post(sender, "message", text, to=to)

    def to_dict(self) -> dict:
        with self._lock:
            return {
                "goal": self.goal,
                "harnesses": self.harnesses,
                "cpu": self.cpu,
                "tasks": [asdict(t) for t in self.tasks.values()],
                "entries": [asdict(e) for e in self.entries],
            }

    def _save(self) -> None:
        if not self.path:
            return
        os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(self.path)), suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, self.path)  # atomic, so readers never see half a file

    # --- notes from outside the process -------------------------------------
    @staticmethod
    def append_note(path: str, actor: str, text: str, task_id: str | None = None) -> None:
        """Used by `python -m noctis board note`, which a harness can run from its own terminal.

        Notes go to a side file next to the board, so they never race the
        manager's writes; the manager merges them in as it goes.
        """
        with open(path + ".notes.jsonl", "a") as f:
            f.write(json.dumps({"actor": actor, "text": text, "task_id": task_id, "at": time.time()}) + "\n")

    def merge_notes(self) -> int:
        if not self.path or not os.path.exists(self.path + ".notes.jsonl"):
            return 0
        side = self.path + ".notes.jsonl"
        with self._lock:
            with open(side) as f:
                lines = f.readlines()
            os.remove(side)
            for line in lines:
                n = json.loads(line)
                self.post(n["actor"], "note", n["text"], n.get("task_id"))
        return len(lines)
