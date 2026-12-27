"""The manager: plans a goal across harnesses, confirms with the user, runs the
harnesses (side by side when the machine can take it), checks their work and
sends weak work back once.

The manager's own thinking (planning and reviewing) comes from a "brain":
- RuleBrain: no model at all, splits by skills (offline, free).
- ProviderBrain: any model through an API (Gemini, OpenRouter, any OpenAI-compatible URL).
- HarnessBrain: one of the installed harnesses, e.g. Claude Code, does the planning.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from typing import Callable

from .cpu import CpuMonitor
from .harnesses import Harness, RunResult
from .providers import Provider
from .whiteboard import Task, Whiteboard

PKG_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PLAN_PROMPT = """You are the manager of a team of coding harnesses. Split the goal into
subtasks and give each to the harness whose skills fit it best. Reply with JSON only:
{{"subtasks": [{{"id": "t1", "title": "...", "instructions": "...", "assignee": "<harness name>"}}]}}

Goal: {goal}
Harnesses (name: skills):
{harnesses}"""

REVIEW_PROMPT = """You are the manager checking a harness's work against its subtask.
Reply with JSON only: {{"verdict": "accept" or "revise", "feedback": "what to fix, or why it passes"}}

Subtask: {title}
Instructions: {instructions}
Output:
{output}"""

TASK_PROMPT = """You are {name}, one of several coding agents run by the Noctis manager.

Overall goal: {goal}
Your task ({task_id}): {title}
Instructions: {instructions}
{extra}
Other tasks on the shared whiteboard: {others}
You can post a progress note to the whiteboard from your terminal:
  {python} -m noctis board note --board {board} --as {name} --task {task_id} "your note"
Do only your task. Finish with a short summary of what you did."""


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        raise ValueError(f"no JSON object in reply: {text[:200]!r}")
    return json.loads(m.group(0))


# --- brains ------------------------------------------------------------------
class RuleBrain:
    """Plans by matching skills, accepts any non-empty successful output."""

    name = "rules"
    STAGES = [
        ("Build it", "Write the code for the goal, with tests.", ["code", "tests"]),
        ("Document it", "Write the README section and usage notes for the goal.", ["docs", "research"]),
    ]

    def plan(self, goal: str, harnesses: list[Harness]) -> list[dict]:
        out = []
        for i, (title, instr, wants) in enumerate(self.STAGES[: max(1, len(harnesses))]):
            out.append({"id": f"t{i+1}", "title": title, "instructions": instr,
                        "assignee": best_fit(wants, harnesses, taken={o["assignee"] for o in out})})
        return out

    def review(self, task: Task, result: RunResult) -> tuple[bool, str]:
        if result.ok:
            return True, "Finished with output."
        return False, result.error or "No output came back. Do the task again and summarise what you did."

    def synthesize(self, goal: str, tasks: list[Task]) -> str:
        return "\n\n".join(f"{t.title} ({t.assignee}): {t.result}" for t in tasks)


class _AskingBrain(RuleBrain):
    """Shared logic for brains backed by a model; falls back to rules if a reply can't be read."""

    def ask(self, prompt: str) -> str:  # pragma: no cover - per brain
        raise NotImplementedError

    def plan(self, goal, harnesses):
        listing = "\n".join(f"- {h.name}: {', '.join(h.skills)}" for h in harnesses)
        try:
            subs = parse_json(self.ask(PLAN_PROMPT.format(goal=goal, harnesses=listing))).get("subtasks") or []
        except (ValueError, json.JSONDecodeError):
            subs = []
        return subs or super().plan(goal, harnesses)

    def review(self, task, result):
        if not result.ok:
            return super().review(task, result)
        try:
            v = parse_json(self.ask(REVIEW_PROMPT.format(title=task.title, instructions=task.instructions,
                                                         output=result.output[:6000])))
            return str(v.get("verdict")).lower() == "accept", str(v.get("feedback", ""))
        except (ValueError, json.JSONDecodeError):
            return True, "Review reply unreadable; accepted as is."


class ProviderBrain(_AskingBrain):
    def __init__(self, provider: Provider):
        self.provider, self.name = provider, f"api:{provider.name}"

    def ask(self, prompt):
        return self.provider.complete("You are the Noctis manager. Follow the format asked for exactly.", prompt).text


class HarnessBrain(_AskingBrain):
    def __init__(self, harness: Harness, cwd: str):
        self.harness, self.cwd, self.name = harness, cwd, f"harness:{harness.name}"

    def ask(self, prompt):
        return self.harness.run(prompt, self.cwd).output


def best_fit(wants: list[str], harnesses: list[Harness], taken: set[str] = frozenset()) -> str:
    def score(h):
        return (sum(w in h.skills for w in wants), h.name not in taken)
    return max(harnesses, key=score).name


# --- manager -----------------------------------------------------------------
class Manager:
    def __init__(self, harnesses: list[Harness], board: Whiteboard, brain=None, cpu: CpuMonitor | None = None,
                 max_parallel: int = 2, max_revisions: int = 1, cwd: str = ".",
                 ask: Callable[[str], str] | None = None):
        if not harnesses:
            raise ValueError("no harnesses to run")
        self.harnesses = {h.name: h for h in harnesses}
        self.board, self.brain = board, brain or RuleBrain()
        self.cpu = cpu or CpuMonitor()
        self.max_parallel, self.max_revisions, self.cwd = max_parallel, max_revisions, cwd
        self.ask = ask  # None means run without questions (--yes)
        self.extra = ""
        board.harnesses = [{"name": h.name, "skills": h.skills, "model": h.model} for h in harnesses]

    # step 1: plan
    def plan(self, goal: str) -> list[Task]:
        self.board.goal = goal
        self.board.post("user", "goal", goal)
        raw = self.brain.plan(goal, list(self.harnesses.values()))
        tasks = []
        for i, s in enumerate(raw):
            assignee = s.get("assignee")
            if assignee not in self.harnesses:
                assignee = list(self.harnesses)[i % len(self.harnesses)]
            tasks.append(Task(str(s.get("id") or f"t{i+1}"), s.get("title", f"Task {i+1}"),
                              s.get("instructions", ""), assignee))
        for t in tasks:
            self.board.add_task(t)
        self.board.post("manager", "plan", f"{len(tasks)} tasks, planned by {self.brain.name}",
                        tasks=[{"id": t.id, "title": t.title, "assignee": t.assignee} for t in tasks])
        return tasks

    # step 2: confirm with the user (edit the split, add to the prompt)
    def confirm(self, tasks: list[Task]) -> bool:
        if self.ask is None:
            return True
        print("\nPlanned split:")
        for t in tasks:
            print(f"  {t.id}: {t.title} -> {t.assignee}  ({t.instructions})")
        for n, h in self.harnesses.items():
            print(f"  harness {n}: {', '.join(h.skills)}")
        moves = self.ask("Move a task? e.g. 't1=codex t2=gemini' (Enter to keep): ").strip()
        for m in moves.split():
            tid, _, name = m.partition("=")
            if tid in self.board.tasks and name in self.harnesses:
                self.board.update(tid, assignee=name)
                self.board.post("user", "assign", f"moved to {name}", tid, assignee=name)
        self.extra = self.ask("Anything every harness should know (stack, folder, limits)? (Enter for none): ").strip()
        go = self.ask("Run this plan? [Y/n]: ").strip().lower()
        return go in ("", "y", "yes")

    # step 3: run, side by side unless the CPU is busy
    def run_all(self, goal: str, tasks: list[Task]) -> None:
        queue = list(tasks)
        running: dict[str, threading.Thread] = {}
        throttled = False
        while queue or running:
            self.board.merge_notes()
            if running and time.time() - getattr(self, "_cpu_at", 0) > 1:
                self._cpu_at = time.time()
                self.board.cpu = round(self.cpu.percent(), 1)
            for tid in [k for k, th in running.items() if not th.is_alive()]:
                running.pop(tid)
            if queue and len(running) < self.max_parallel:
                busy = bool(running) and self.cpu.busy()
                if busy:
                    if not throttled:
                        self.board.post("manager", "throttle",
                                        f"CPU over {self.cpu.limit:.0f}%, queuing the rest one at a time")
                        throttled = True
                else:
                    t = queue.pop(0)
                    th = threading.Thread(target=self._run_task, args=(goal, t), daemon=True)
                    running[t.id] = th
                    th.start()
                    continue
            time.sleep(0.1)
        self.board.merge_notes()

    def _run_task(self, goal: str, task: Task) -> None:
        h = self.harnesses[task.assignee]
        feedback = None
        while True:
            self.board.update(task.id, status="claimed")
            self.board.post(h.name, "claim", task.title, task.id, round=task.rounds)
            prompt = TASK_PROMPT.format(
                name=h.name, goal=goal, task_id=task.id, title=task.title, instructions=task.instructions,
                extra=f"Note from the user: {self.extra}\n" if self.extra else "",
                others="; ".join(f"{t.id} {t.title} ({t.assignee})" for t in self.board.tasks.values() if t.id != task.id) or "none",
                board=self.board.path or "(not saved)", python=sys.executable)
            if feedback:
                prompt += f"\n\nYour last output:\n{task.result}\n\nFeedback from the manager: {feedback}"
            env = {"NOCTIS_BOARD": self.board.path or "", "NOCTIS_TASK_ID": task.id, "NOCTIS_ROUND": str(task.rounds),
                   # lets the harness run `python -m noctis board note` from any folder
                   "PYTHONPATH": os.pathsep.join(filter(None, [PKG_ROOT, os.environ.get("PYTHONPATH")]))}
            result = h.run(prompt, self.cwd, env)
            self.board.update(task.id, result=result.output)
            self.board.post(h.name, "result", result.output or f"(no output) {result.error}", task.id,
                            ok=result.ok, seconds=round(result.seconds, 1))
            ok, feedback = self.brain.review(task, result)
            self.board.post("manager", "review", feedback, task.id, verdict="accept" if ok else "revise")
            if ok:
                self.board.update(task.id, status="done")
                return
            if task.rounds >= self.max_revisions:
                self.board.update(task.id, status="failed")
                self.board.post("manager", "error", "Still not right after a second try; left for you", task.id)
                return
            self.board.update(task.id, status="sent_back", rounds=task.rounds + 1)
            self.board.post("manager", "sent_back", feedback, task.id)

    # all steps
    def run(self, goal: str) -> str | None:
        tasks = self.plan(goal)
        if not self.confirm(tasks):
            self.board.post("user", "error", "Plan not confirmed; nothing ran")
            return None
        self.run_all(goal, list(self.board.tasks.values()))
        final = self.brain.synthesize(goal, list(self.board.tasks.values()))
        self.board.post("manager", "final", final)
        return final
