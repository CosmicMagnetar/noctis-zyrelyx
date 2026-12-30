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

from .term import Field, Keys, Line, Screen, clean, pad, wrap
from .view import load, snapshot
from .whiteboard import Whiteboard

SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
BUSY = ("working", "handing in", "being checked", "sent back")
LOOKS = {  # state of an agent -> icon, word, style
    "idle": ("○", "free", "dim"),
    "working": ("", "working", "cyan"),
    "handing in": ("", "handing in", "cyan"),
    "being checked": ("", "being checked", "yellow"),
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


def _row(icon: str, style: str, who: str, rest: Line) -> Line:
    return [("  ", ""), (pad(icon, 2), style), (pad(who, 14), "bold"), *rest]


def _more(text: str, width: int, style: str, most: int = 4) -> list[Line]:
    """Continuation lines, set in under the text of the row above."""
    return [[(" " * 18, ""), (l, style)] for l in wrap(text, width - 20, most)]


def event_lines(e: dict, width: int, titles: dict[str, str]) -> list[Line]:
    """One whiteboard entry as lines for the scrollback. Empty when the panel already says it."""
    kind, data, tid = e["kind"], e.get("data") or {}, e.get("task_id")
    who, text = clean(e["actor"]), clean(e["text"])
    task = f"{tid} {clean(titles.get(tid, ''))}".strip() if tid else ""
    took = f"  {clock(data['seconds'])}" if data.get("seconds", 0) >= 1 else ""
    if kind == "claim":
        return [_row("▸", "cyan", who, [("again: " if data.get("round") else "", "yellow"), (task, "")])]
    if kind == "note":
        return [_row("·", "dim", who, [(text, "dim")])]
    if kind == "message":
        return [_row("›", "bold", "you", [(f"to {clean(data.get('to') or 'everyone')}: ", "dim"), (text, "")])]
    if kind == "result":
        if data.get("ok") is False:
            return [_row("✗", "red", who, [(f"stopped on {tid}{took}", "red")]), *_more(text, width, "dim")]
        files = ", ".join(map(clean, data.get("files") or []))
        return [_row("↑", "cyan", who, [(f"handed in {tid}{took}", ""), (f"  {files}" if files else "", "dim")])]
    if kind == "check":
        ok = data.get("ok")
        rows = [_row("✓" if ok else "✗", "green" if ok else "red", "check",
                     [(text, "" if ok else "red"), (f"  {tid}" if tid else "", ""), (took, "dim")])]
        tail = [] if ok else [l for l in str(data.get("tail", "")).splitlines() if re.search(r"\w", l)][-5:]
        return rows + [[(" " * 18, ""), (clean(l), "dim")] for l in tail]
    if kind == "review":  # a "revise" is followed by a sent_back entry with the same words
        return [_row("✓", "green", "review", [(f"{tid} ", ""), (text, "dim")])] if data.get("verdict") == "accept" \
            and text != "Finished with output." else []
    if kind == "merge":
        return [_row("✓", "green", "accepted", [(task, "")])]
    if kind == "sent_back":
        return [_row("↺", "yellow", "sent back", [(task, "yellow")]), *_more(e["text"].split("\n")[0], width, "dim", 3)]
    if kind == "handoff":
        return [_row("⇄", "yellow", "handed over", [(f"{tid} ", ""), (text, "yellow")])]
    if kind == "error":
        first, *rest = wrap(text, width - 20) or [""]
        return [_row("✗", "red", task and tid or who, [(first, "red")]), *[[(" " * 18, ""), (l, "red")] for l in rest]]
    if kind in ("throttle", "assign"):
        return [_row("·", "dim", who, [(f"{tid} " if tid else "", ""), (text, "dim")])]
    return []  # goal, plan and final have views of their own


def plan_lines(tasks: list[dict], width: int) -> list[Line]:
    out: list[Line] = [[], [("  Plan", "bold")]]
    for t in tasks:
        after = f"  after {', '.join(t['needs'])}" if t.get("needs") else ""
        out.append([("  ", ""), (pad(t["id"], 5), "dim"), (pad(clean(t["assignee"]), 14), "cyan"),
                    (clean(t["title"]), "bold"), (after, "dim")])
        out += [[(" " * 21, ""), (l, "dim")] for l in wrap(t.get("instructions", ""), width - 23, 2)]
    return out + [[]]


def result_lines(snap: dict, final: dict, width: int, seconds: float | None = None) -> list[Line]:
    ok, tasks = final["data"].get("ok"), snap["tasks"]
    done = sum(t["status"] == "done" for t in tasks)
    out: list[Line] = [[], [("  ✓ " if ok else "  ! ", "bold green" if ok else "bold yellow"),
                            (f"{done} of {len(tasks)} tasks accepted", "bold"),
                            (f"  in {clock(seconds)}" if seconds else "", "dim")]]
    for t in tasks:
        icon, word, style = TASK_LOOKS.get(t["status"], ("–", t["status"], "dim"))
        files = ", ".join(map(clean, t.get("files") or []))
        out.append([("    ", ""), (f"{icon} ", style), (pad(t["id"], 5), "dim"), (pad(clean(t["assignee"]), 14), ""),
                    (clean(t["title"]), ""), (f"  {word}" if t["status"] != "done" else "", style),
                    (f"  {files}" if files else "", "dim")])
    last = next((e for e in reversed(snap["entries"]) if e["kind"] == "check"), None)
    if last:
        good = last["data"].get("ok")
        out.append([("    ", ""), ("✓ " if good else "✗ ", "green" if good else "red"), (clean(last["text"]), "")])
    if final["data"].get("branch"):
        out.append([("    ", ""), ("Your branch is unchanged. Result: ", ""), (clean(final["data"]["branch"]), "cyan")])
    return out + [[]]


def panel_lines(snap: dict, width: int, now: float, started: float | None, stopping: bool = False) -> list[Line]:
    """The live block: how far the run is, and one row per agent."""
    spin = SPIN[int(now * 10) % len(SPIN)]
    tasks, entries = snap["tasks"], snap["entries"]
    done = sum(t["status"] == "done" for t in tasks)
    word = "Stopping" if stopping else "Working" if tasks else "Planning"
    head: Line = [("  ", ""), (f"{spin} ", "cyan"), (word, "bold"),
                  (f"  {clock(now - started)}" if started else "", "dim"),
                  (f"  {done} of {len(tasks)} accepted" if tasks else "", "dim")]
    if snap["cpu"] is not None:
        head.append((f"  CPU {snap['cpu']:.0f}%", "yellow" if snap["throttled"] else "dim"))
    if snap["throttled"]:
        head.append((", one at a time", "yellow"))
    if snap["demo"]:
        head.append(("  demo: scripted stand-ins, not AI", "yellow"))
    out: list[Line] = [[], head]
    for d in snap["desks"] if tasks else []:
        icon, word, style = LOOKS.get(d["state"], ("?", d["state"], ""))
        busy = d["state"] in BUSY
        row: Line = [("  ", ""), (f"{icon or spin} ", style), (pad(clean(d["name"]), 14), "bold" if busy else ""),
                     (pad(word, 15), style)]
        if busy:
            since = next((e["at"] for e in reversed(entries) if e["kind"] == "claim" and e["actor"] == d["name"]), now)
            row += [(f"{clock(now - since):>5}  ", "dim"), (f"{d['task']} {clean(d['title'])}", "")]
        out.append(row)
    return out


class LiveRun:
    """Shows a run while it happens and takes the user's keys. The manager works in its own thread."""

    def __init__(self, screen: Screen | None = None):
        self.screen, self.field = screen or Screen(), Field()
        self.events: queue.Queue = queue.Queue()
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
                if "\x03" in typed and self._interrupt():
                    raise KeyboardInterrupt
                for text in self.field.feed(typed.replace("\x03", "")):
                    self._entered(text)
        if "error" in box:
            raise box["error"]
        if self._stopping:
            raise KeyboardInterrupt
        return box["final"]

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
            if e.kind == "plan":
                self.say(*plan_lines(board["tasks"], width))
            elif e.kind == "final":
                self.say(*result_lines(snapshot(board), entry, width, time.time() - started))
            else:
                self.say(*event_lines(entry, width, self.titles))

    def _live(self, snap: dict, started: float) -> list[Line]:
        width = self.screen.size[0]
        if self._waiting:
            return [[("  Run this plan?", "bold")],
                    [("  Enter runs it · t1=codex moves a task · n cancels · anything else is a note for every agent", "dim")],
                    [], self.field.line("Enter to run", width)]
        out = panel_lines(snap, width, time.time(), started, bool(self._stopping))
        if self._stopping:
            return out + [[], [("  Ending the agents. Ctrl+C again leaves at once.", "dim")]]
        if snap["tasks"]:
            out += [[], self.field.line("Write to every agent, or @name", width),
                    [("    They read it at their next task or try · Ctrl+C stops the run", "dim")]]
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
    screen, field, seen, snap, due = Screen(), Field(), 0, snapshot(load("")), 0.0
    with screen, Keys() as keys:
        while True:
            width = screen.size[0]
            if time.time() >= due:
                due, board = time.time() + interval, load(path)
                snap = snapshot(board)
                titles = {t["id"]: t["title"] for t in board["tasks"]}
                for e in board["entries"][seen:]:
                    if e["kind"] == "goal":
                        screen.update([[], [("  › ", "bold"), (clean(e["text"]), "bold")]])
                    elif e["kind"] == "plan":
                        screen.update(plan_lines(board["tasks"], width))
                    elif e["kind"] == "final":
                        screen.update(result_lines(snap, e, width, e["at"] - board["entries"][0]["at"]))
                        return
                    else:
                        screen.update(event_lines(e, width, titles))
                seen = len(board["entries"])
            started = board["entries"][0]["at"] if board["entries"] else None
            screen.update(live=[*panel_lines(snap, width, time.time(), started), [],
                                field.line("Write to every agent", width),
                                [("    Ctrl+C closes this view; the run goes on", "dim")]])
            typed = keys.read(0.1)
            if "\x03" in typed:
                return
            for text in field.feed(typed):
                if text:
                    Whiteboard.append_note(path, "user", text)
