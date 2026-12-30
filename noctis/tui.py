"""The terminal view of a run.

What happened scrolls by and stays in the scrollback; underneath, a live panel shows who is doing
what right now, with a field to approve the plan or write to the agents. `noctis run` drives it
from the run itself, `noctis watch` from a whiteboard file.
"""

from __future__ import annotations

import queue
import re
import threading
import time

from .companion import Companion, card, ending, shown
from .term import Field, Keys, Line, Screen, agent, clean, frame, pad, wrap
from .view import load, snapshot
from .whiteboard import Whiteboard

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
WIDEST = 104  # frames stop growing here, so lines stay readable
BUSY = ("working", "handing in", "being checked", "sent back")
LOOKS = {  # state of an agent -> icon, word, style
    "idle": ("○", "free", "dim"),
    "working": ("", "working", "yellow"),
    "handing in": ("", "handing in", "yellow"),
    "being checked": ("", "being checked", "cyan"),
    "waiting": ("○", "free", "dim"),
    "sent back": ("", "trying again", "yellow"),
    "done": ("✓", "done", "green"),
    "failed": ("✗", "failed", "red"),
    "out": ("✗", "can't continue", "red"),
}
TASK_LOOKS = {"done": ("✓", "accepted", "green"), "failed": ("✗", "needs you", "red"),
              "skipped": ("–", "not started", "yellow")}


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _row(icon: str, style: str, who: str, rest: Line, name: str = "bold") -> Line:
    return [("  ", ""), (pad(icon, 2), style), (pad(who, 14), name), *rest]


def _more(text: str, width: int, style: str, most: int = 4, bar: str = "dim") -> list[Line]:
    """Continuation lines, set in under the text of the row above, along a bar."""
    return [[(" " * 18, ""), ("▏", bar), (l, style)] for l in wrap(text, width - 21, most)]


def event_lines(e: dict, width: int, titles: dict[str, str]) -> list[Line]:
    """One whiteboard entry as lines for the scrollback. Empty when the panel already says it."""
    kind, data, tid = e["kind"], e.get("data") or {}, e.get("task_id")
    who, text = clean(e["actor"]), clean(e["text"])
    mine, chip = f"bold {agent(who)}", (f"{tid} ", "dim") if tid else ("", "")
    title = clean(titles.get(tid, "")) if tid else ""
    took = f"  {clock(data['seconds'])}" if data.get("seconds", 0) >= 1 else ""
    if kind == "claim":
        return [_row("▸", agent(who), who, [("tries again: " if data.get("round") else "", "yellow"), chip, (title, "bold")], mine)]
    if kind == "note":
        return [_row("", "", who, [(text, "dim")], agent(who))]
    if kind == "message":
        return [_row("›", "yellow", "you", [(f"to {clean(data.get('to') or 'everyone')}: ", "dim"), (text, "")], "bold yellow")]
    if kind == "result":
        if data.get("ok") is False:
            return [_row("✗", "red", who, [("stopped on ", "red"), chip, (took, "dim")], mine), *_more(text, width, "dim", bar="red")]
        files = ", ".join(map(clean, data.get("files") or []))
        return [_row("↑", agent(who), who, [("hands in ", ""), chip, (files or "no file changes", "" if files else "dim"), (took, "dim")], mine)]
    if kind == "check":
        ok = data.get("ok")
        color = "green" if ok else "red"
        rows = [_row("✓" if ok else "✗", f"bold {color}", "check", [chip, (text, "" if ok else "red"), (took, "dim")], f"bold {color}")]
        tail = [] if ok else [l for l in str(data.get("tail", "")).splitlines()
                              if re.search(r"\w", l) and not l.lstrip().startswith("File ")][-4:]
        return rows + [[(" " * 18, ""), ("▏", "red"), (clean(l), "dim")] for l in tail]
    if kind == "review":  # a "revise" is followed by a sent_back entry with the same words
        return [_row("✓", "green", "review", [chip, (text, "dim")])] if data.get("verdict") == "accept" \
            and text != "Finished with output." else []
    if kind == "merge":
        return [_row("✓", "bold green", "accepted", [chip, (title, "bold")], "bold green")]
    if kind == "sent_back":
        return [_row("↺", "bold yellow", "sent back", [chip, (title, "bold")], "bold yellow"),
                *_more(e["text"].split("\n")[0], width, "dim", 3, "yellow")]
    if kind == "handoff":
        return [_row("⇄", "bold yellow", "handed over", [chip, (text, "")], "bold yellow")]
    if kind == "error":
        first, *rest = wrap(text, width - 20) or [""]
        return [_row("✗", "bold red", tid or who, [(first, "red")], "bold red"), *[[(" " * 18, ""), (l, "red")] for l in rest]]
    if kind in ("throttle", "assign"):
        return [_row("", "", who, [chip, (text, "dim")], agent(who))]
    return []  # goal, plan and final have views of their own


def plan_lines(tasks: list[dict], width: int) -> list[Line]:
    width, rows = min(width - 1, WIDEST), []
    for t in tasks:
        name = clean(t["assignee"])
        after = f"  after {', '.join(t['needs'])}" if t.get("needs") else ""
        rows.append([(pad(t["id"], 4), "dim"), ("● ", agent(name)), (pad(name, 13), f"bold {agent(name)}"), (clean(t["title"]), "bold"), (after, "yellow")])
        rows += [[(" " * 19, ""), (l, "dim")] for l in wrap(t.get("instructions", ""), width - 27, 2)]
    return [[], *frame(rows, width, [("Plan", "bold"), (f" {len(tasks)} {'task' if len(tasks) == 1 else 'tasks'}", "dim")]), []]


def _bar(tasks: list[dict], width: int) -> Line:
    """One piece per task, in the colour of how it stands."""
    style = {"done": "green", "claimed": "yellow", "sent_back": "yellow", "failed": "red", "skipped": "red"}
    each = max(2, min(12, width // max(1, len(tasks)) - 1))
    return [piece for t in tasks for piece in (("━" * each, style.get(t["status"], "dim")), (" ", ""))]


def result_lines(snap: dict, final: dict, width: int, seconds: float | None = None) -> list[Line]:
    ok, tasks, width = final["data"].get("ok"), snap["tasks"], min(width - 1, WIDEST)
    done = sum(t["status"] == "done" for t in tasks)
    rows: list[Line] = []
    for t in tasks:
        icon, word, style = TASK_LOOKS.get(t["status"], ("–", t["status"], "dim"))
        files, name = ", ".join(map(clean, t.get("files") or [])), clean(t["assignee"])
        rows.append([(f"{icon} ", f"bold {style}"), (pad(t["id"], 4), "dim"), (pad(name, 14), agent(name)), (clean(t["title"]), "bold"),
                     (f"  {word}" if t["status"] != "done" else "", style)])
        if files:
            rows.append([(" " * 20, ""), (files, "dim")])
    last = next((e for e in reversed(snap["entries"]) if e["kind"] == "check"), None)
    if last:
        good = last["data"].get("ok")
        rows += [[], [("✓ " if good else "✗ ", "bold green" if good else "bold red"), (clean(last["text"]), "")]]
    if final["data"].get("branch"):
        rows += [[] if not last else None, [("  Your branch is unchanged. The result is on ", "dim"), (clean(final["data"]["branch"]), "")]]
    color = "green" if ok else "yellow"
    title = [(f"{done} of {len(tasks)} tasks accepted", f"bold {color}"), (f" in {clock(seconds)}" if seconds else "", "dim")]
    return [[], *frame([r for r in rows if r is not None], width, title, color), []]


def panel_lines(snap: dict, width: int, now: float, started: float | None, stopping: bool = False) -> list[Line]:
    """The live block: how far the run is, the to-do list, and what each agent is doing right now."""
    width = min(width - 1, WIDEST)
    spin = SPIN[int(now * 10) % len(SPIN)]
    tasks, entries = snap["tasks"], snap["entries"]
    done = sum(t["status"] == "done" for t in tasks)
    word = "Stopping" if stopping else "Working" if tasks else "Planning"
    title: Line = [(f"{spin} ", "yellow"), (word, "bold"), (f" {clock(now - started)}" if started else "", "dim")]
    if snap["demo"]:
        title.append(("  demo: scripted stand-ins, not AI", "yellow"))
    count = f"  {done} of {len(tasks)} accepted"
    rows: list[Line] = [[*_bar(tasks, width - 8 - len(count)), (count, "")]] if tasks else [[("The planner is splitting the goal", "dim")]]
    side = [f"CPU {snap['cpu']:.0f}%" if snap["cpu"] is not None else "", "one agent at a time" if snap["throttled"] else ""]
    if any(side):
        rows[0].append(("  " + ", ".join(filter(None, side)), "yellow" if snap["throttled"] else "dim"))
    from .browse import doing, task_state
    for t in tasks:
        icon, word, style, at = task_state(t, snap)
        name = clean(t["assignee"])
        since = f" {clock(now - at['since'])}" if at and at["since"] else ""
        rows.append([(f"{icon or spin} ", f"bold {style}" if style != "dim" else "dim"), (pad(clean(t["title"]), max(16, min(46, width - 50))), "" if style == "dim" else "bold"),
                     ("  ", ""), (pad(name, 14), f"bold {agent(name)}" if at else agent(name)), (word, style), (since, "dim")])
        if at and doing(at):
            rows.append([("  └ ", "dim"), (doing(at), "dim")])
    out = [clean(d["name"]) for d in snap["desks"] if d["state"] == "out"]
    if out:
        rows += [[], [("✗ ", "red"), (" and ".join(out), "bold"), (" can't continue. ", "red"), ("Press Tab to see why and how to fix it.", "dim")]]
    return [[], *frame(rows, width, title)]


def ask_lines(field: Field, hint: str, below: str, size: tuple[int, int]) -> list[Line]:
    """The field to type in, framed when there is room."""
    width = min(size[0] - 1, WIDEST)
    line = field.line(hint, width - 6)
    box = frame([line], width) if size[1] >= 20 else [[("  ", ""), *line]]
    return [*box, [("    " + below, "dim")]]


def farewell(screen: Screen, snap: dict, final: dict) -> list[Line]:
    """The companion's face on how a run ended."""
    return [*card(*ending(snap, bool(final["data"].get("ok"))), 1.0, screen.size[0]), []] if shown(screen) and snap["tasks"] else []


class LiveRun:
    """Shows a run while it happens and takes the user's keys. The manager works in its own thread."""

    def __init__(self, screen: Screen | None = None):
        self.screen, self.field = screen or Screen(), Field()
        self.events: queue.Queue = queue.Queue()
        self.pet = Companion()
        self.titles: dict[str, str] = {}
        self._waiting: threading.Event | None = None  # set while the plan waits for a yes
        self._approved = False
        self._stopping = 0

    def say(self, *lines: Line) -> None:
        self.screen.update([*lines])

    # called from the manager's thread
    def approve(self, tasks) -> bool:
        if self._stopping:
            return False
        waiting = threading.Event()
        self.events.put(waiting)
        waiting.wait()
        return self._approved and not self._stopping

    def run(self, mgr, goal: str, ask: bool = True) -> str | None:
        self.mgr, board, box = mgr, mgr.board, {}
        board.subscribe(self.events.put)
        if ask:
            mgr.approve = self.approve

        def work():
            try:
                box["final"] = mgr.run(goal)
            except BaseException as e:  # raised again below, in the caller's thread
                box["error"] = e

        started = time.time()
        worker = threading.Thread(target=work, daemon=True)
        worker.start()
        with self.screen, Keys() as keys:
            while worker.is_alive() or not self.events.empty():
                self._show_events(started)
                snap = snapshot(board.to_dict())
                self.screen.update(live=self._live(snap, started))
                typed = keys.read(0.08)
                if "\t" in typed and not self.field.text and board.tasks and not self._waiting and not self._stopping:
                    self._browse(keys, worker, board)
                    continue
                if "\x03" in typed and self._interrupt():
                    raise KeyboardInterrupt
                for text in self.field.feed(typed.replace("\x03", "")):
                    self._entered(text)
        if "error" in box:
            raise box["error"]
        if self._stopping:
            raise KeyboardInterrupt
        return box["final"]

    def _browse(self, keys: Keys, worker: threading.Thread, board: Whiteboard, tab: str = "tasks") -> None:
        from .browse import Browser
        self.screen.update(live=[])
        Browser(lambda: snapshot(board.to_dict()), tab, send=lambda text, to: self.mgr.board.post("user", "message", text, to=to or None)
                ).show(self.screen, keys, worker.is_alive)

    def _show_events(self, started: float) -> None:
        width = self.screen.size[0]
        while not self.events.empty():
            e = self.events.get()
            if isinstance(e, threading.Event):
                self._waiting = e
                if self._stopping:
                    self._answer(False)
                continue
            board = self.mgr.board.to_dict()
            self.titles = {t["id"]: t["title"] for t in board["tasks"]}
            entry = {"actor": e.actor, "kind": e.kind, "task_id": e.task_id, "text": e.text, "data": e.data}
            self.pet.react(entry)
            if e.kind == "plan":
                self.say(*plan_lines(board["tasks"], width))
            elif e.kind == "final":
                self.say(*result_lines(snapshot(board), entry, width, time.time() - started), *farewell(self.screen, snapshot(board), entry))
            else:
                self.say(*event_lines(entry, width, self.titles))

    def _live(self, snap: dict, started: float) -> list[Line]:
        size = self.screen.size
        width, now = size[0], time.time()
        # the to-do list comes first: the companion only shows where it fits above it
        room = 21 + 2 * len(snap["tasks"])
        pet = self.pet.lines(snap, now, width, bool(self._waiting), bool(self._stopping)) if shown(self.screen, room) else []
        if self._waiting:
            return [*pet, [], [("  Run this plan?", "bold")],
                    *ask_lines(self.field, "Press Enter to run it", "t1=codex moves a task · n cancels · other text is a note for every agent", size)]
        out = [*pet, *panel_lines(snap, width, now, started, bool(self._stopping))]
        if self._stopping:
            return out + [[], [("  Ending the agents. Ctrl+C again leaves at once.", "dim")]]
        if snap["tasks"]:
            out += ask_lines(self.field, "Write to every agent, or @name", "Tab shows every task and agent · /office opens the 3D room · Ctrl+C stops", size)
        return out

    def _answer(self, yes: bool) -> None:
        self._approved, waiting = yes, self._waiting
        self._waiting = None
        waiting.set()

    def _entered(self, text: str) -> None:
        if self._stopping:
            return
        if not self._waiting:
            if text and self.mgr.board.tasks:
                self._message(text)
            return
        moves = [w.partition("=") for w in text.split()]
        if text.lower() in ("", "y", "yes"):
            self._answer(True)
        elif text.lower() in ("n", "no", "cancel", "q"):
            self._answer(False)
        elif all(eq and tid in self.mgr.board.tasks for tid, eq, _ in moves):
            for tid, _, name in moves:
                if not self.mgr.move(tid, name):
                    self.say([(f"  No agent called {clean(name)} in this run. ", "yellow"),
                              (f"There is {', '.join(self.mgr.harnesses)}.", "dim")])
        else:
            self.mgr.extra = f"{self.mgr.extra}\n{text}".strip()
            self.say([("  › ", "bold"), ("noted for every agent: ", "dim"), (clean(text), "")])

    def _message(self, text: str) -> None:
        if text.startswith("/"):
            if text == "/office" and self.mgr.board.path:
                from .server import open_office
                return self.say([("  Office: ", "dim"), (open_office(self.mgr.board.path), "")])
            if text == "/pet":
                return self.pet.pet()
            return self.say([("  While a run is going there are /office and /pet. Ctrl+C stops the run.", "yellow")])
        name, _, rest = text[1:].partition(" ") if text.startswith("@") else ("", "", text)
        if name and name not in self.mgr.harnesses:
            self.say([(f"  No agent called {clean(name)} in this run.", "yellow")])
        elif rest.strip():
            self.mgr.board.post("user", "message", rest.strip(), to=name or None)

    def _interrupt(self) -> bool:
        """Ctrl+C: the first ends the run properly, the second doesn't wait for that."""
        self._stopping += 1
        if self._stopping == 1:
            if self._waiting:
                self._answer(False)
            threading.Thread(target=self.mgr.stop, daemon=True).start()
        return self._stopping > 1


def watch(path: str, interval: float = 0.5) -> None:
    """Follow a run in another terminal, from its whiteboard file, until it ends."""
    screen, field, seen, snap, due, pet = Screen(), Field(), 0, snapshot(load("")), 0.0, Companion()
    with screen, Keys() as keys:
        while True:
            width = screen.size[0]
            if time.time() >= due:
                due, board = time.time() + interval, load(path)
                snap = snapshot(board)
                titles = {t["id"]: t["title"] for t in board["tasks"]}
                for e in board["entries"][seen:]:
                    pet.react(e)
                    if e["kind"] == "goal":
                        screen.update([[], [("  › ", "bold"), (clean(e["text"]), "bold")]])
                    elif e["kind"] == "plan":
                        screen.update(plan_lines(board["tasks"], width))
                    elif e["kind"] == "final":
                        screen.update([*result_lines(snap, e, width, e["at"] - board["entries"][0]["at"]), *farewell(screen, snap, e)])
                        return
                    else:
                        screen.update(event_lines(e, width, titles))
                seen = len(board["entries"])
            started = board["entries"][0]["at"] if board["entries"] else None
            now = time.time()
            above = pet.lines(snap, now, width) if shown(screen, 21 + 2 * len(snap["tasks"])) else []
            screen.update(live=[*above, *panel_lines(snap, width, now, started),
                                *ask_lines(field, "Write to every agent", "Ctrl+C closes this view; the run goes on", screen.size)])
            typed = keys.read(0.1)
            if "\x03" in typed:
                return
            for text in field.feed(typed):
                if text:
                    Whiteboard.append_note(path, "user", text)
