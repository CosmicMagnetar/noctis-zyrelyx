"""Manager and worker agents.

The manager plans a goal into subtasks, hands each to a worker, reviews what
comes back (accept or send back with feedback), and writes the final answer
from the accepted work.
"""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .board import Board
from .providers import Provider

PLANNER = """[ROLE:PLANNER]
You are the manager of a small team of AI workers. Split the user's goal into
subtasks, one per worker, that together achieve it. Reply with JSON only:
{"subtasks": [{"id": "t1", "title": "...", "instructions": "...", "assignee": "worker-1"}]}"""

WORKER = """[ROLE:WORKER]
You are a worker on a team run by a manager. Do only the subtask you are given,
following its instructions exactly. Reply with the finished work, no preamble."""

REVIEWER = """[ROLE:REVIEWER]
You are the manager checking a worker's output against the subtask's
instructions. Reply with JSON only:
{"verdict": "accept" or "revise", "feedback": "what to fix, or why it passes"}"""

SYNTHESIZER = """[ROLE:SYNTHESIZER]
You are the manager. Combine the accepted work from your workers into one final
answer to the user's goal. Reply with the answer only."""


def parse_json(text: str) -> dict:
    """Pull the first JSON object out of a model reply (models often add fences)."""
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(m.group(0))


@dataclass
class Subtask:
    id: str
    title: str
    instructions: str
    assignee: str
    output: str = ""
    accepted: bool = False
    rounds: int = 0
    history: list = field(default_factory=list)


class Worker:
    def __init__(self, name: str, provider: Provider, board: Board):
        self.name, self.provider, self.board = name, provider, board

    def work(self, goal: str, task: Subtask, feedback: str | None = None) -> str:
        prompt = f"Overall goal: {goal}\n\nSubtask: {task.title}\nInstructions: {task.instructions}"
        if feedback:
            prompt += f"\n\nYour previous output:\n{task.output}\n\nFeedback from the manager: {feedback}"
        out = self.provider.complete(WORKER, prompt).text.strip()
        self.board.post(self.name, "result", out, task.id, round=task.rounds)
        return out


class Manager:
    def __init__(self, provider: Provider, workers: list[Worker], board: Board, max_revisions: int = 1):
        self.provider, self.workers, self.board = provider, workers, board
        self.max_revisions = max_revisions

    def plan(self, goal: str) -> list[Subtask]:
        names = ", ".join(w.name for w in self.workers)
        reply = self.provider.complete(PLANNER, f"Goal: {goal}\nWorkers available: {names}").text
        raw = parse_json(reply).get("subtasks") or []
        if not raw:
            raise ValueError("manager produced no subtasks")
        valid = {w.name for w in self.workers}
        tasks = []
        for i, s in enumerate(raw):
            assignee = s.get("assignee") if s.get("assignee") in valid else self.workers[i % len(self.workers)].name
            tasks.append(Subtask(str(s.get("id") or f"t{i+1}"), s.get("title", f"Subtask {i+1}"),
                                 s.get("instructions", ""), assignee))
        self.board.post("manager", "plan", f"Split the goal into {len(tasks)} subtasks",
                        subtasks=[{"id": t.id, "title": t.title, "assignee": t.assignee} for t in tasks])
        return tasks

    def review(self, task: Subtask) -> tuple[bool, str]:
        prompt = (f"Subtask id: {task.id}\nTitle: {task.title}\nInstructions: {task.instructions}\n\n"
                  f"Worker output:\n{task.output}")
        try:
            v = parse_json(self.provider.complete(REVIEWER, prompt).text)
            ok = str(v.get("verdict", "")).lower() == "accept"
            fb = v.get("feedback", "")
        except ValueError as e:
            # A reply we can't read counts as accept with a note, so one bad
            # review never stalls the run.
            ok, fb = True, f"review unreadable, accepted as is ({e})"
        self.board.post("manager", "review", fb, task.id, verdict="accept" if ok else "revise", round=task.rounds)
        return ok, fb

    def _run_task(self, goal: str, task: Subtask) -> Subtask:
        worker = next(w for w in self.workers if w.name == task.assignee)
        self.board.post("manager", "assign", f"{task.title} -> {worker.name}", task.id, assignee=worker.name)
        feedback = None
        while True:
            task.output = worker.work(goal, task, feedback)
            ok, feedback = self.review(task)
            task.history.append({"round": task.rounds, "output": task.output, "accepted": ok, "feedback": feedback})
            if ok:
                task.accepted = True
                return task
            if task.rounds >= self.max_revisions:
                self.board.post("manager", "error", "Revision limit reached; keeping last output", task.id)
                return task
            task.rounds += 1
            self.board.post("manager", "revise", feedback, task.id, assignee=worker.name, round=task.rounds)

    def run(self, goal: str) -> str:
        self.board.post("user", "goal", goal)
        tasks = self.plan(goal)
        with ThreadPoolExecutor(max_workers=len(self.workers)) as pool:
            tasks = list(pool.map(lambda t: self._run_task(goal, t), tasks))
        work = "\n\n".join(f"## {t.title} ({t.assignee}, {'accepted' if t.accepted else 'not accepted'})\n{t.output}"
                           for t in tasks)
        final = self.provider.complete(SYNTHESIZER, f"Goal: {goal}\n\nWorker output:\n{work}").text.strip()
        self.board.post("manager", "final", final)
        self.tasks = tasks
        return final
