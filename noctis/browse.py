"""The full-screen view of a run in the terminal: every task and every agent, one click or key away.

`/tasks` and `/agents` open it from the prompt, Tab opens it while a run is going.
"""

from __future__ import annotations

import time
from typing import Callable

from .harnesses import REMEDY, roster
from .term import Field, FullScreen, Keys, Line, Screen, agent, clean, fill, pad, plain, width_of, wrap
from .tui import BUSY, LOOKS, SPIN, TASK_LOOKS, clock, event_lines

TABS = ("tasks", "agents")


def task_state(t: dict, snap: dict) -> tuple[str, str, str, dict | None]:
    """Icon, word and style of a task, and the agent at work on it."""
    at = next((d for d in snap["desks"] if d["task"] == t["id"] and d["state"] in BUSY), None)
    if at and t["status"] not in TASK_LOOKS:
        icon, word, style = LOOKS[at["state"]]
        return icon, word, style, at
    return (*TASK_LOOKS.get(t["status"], ("○", "waiting", "dim")), None)


def doing(d: dict) -> str:
    """What an agent is busy with, in a few words."""
    if d["state"] == "being checked":
        return f"your check is running on {d['task']}"
    if d["state"] == "out":
        return REMEDY.get(d["why"], "It stopped, so its tasks went to another agent.")
    return clean(d["doing"] or d["title"]) if d["state"] in BUSY else ""


class Browser:
    """`news` gives a snapshot of the run. Returns a command to run when the user picks one."""

    def __init__(self, news: Callable[[], dict], tab: str = "tasks", send: Callable[[str, str], None] | None = None, setup: bool = False):
        self.news, self.tab, self.send, self.setup = news, tab, send, setup
        self.at = {"tasks": 0, "agents": 0}
        self.scroll, self.field, self.note = 0, Field(), ""
        self.known = roster()
        self.hits: dict[int, int] = {}   # row on screen -> item in the list
        self.tabs: list[tuple[int, int, str]] = []

    # --- what there is ----------------------------------------------------------
    def items(self, snap: dict) -> list[dict]:
        if self.tab == "tasks":
            return snap["tasks"]
        here = {d["name"] for d in snap["desks"]}
        return [*snap["desks"], *sorted((a for a in self.known if a["name"] not in here), key=lambda a: not a["installed"])]

    def _row(self, item: dict, snap: dict, spin: str, width: int) -> list[Line]:
        if self.tab == "tasks":
            icon, word, style, at = task_state(item, snap)
            name = clean(item["assignee"])
            return [[(f"{icon or spin} ", style), (pad(item["id"], 4), "dim"), (pad(clean(item["title"]), width - 7), "bold")],
                    [("      ", ""), (name, agent(name)), (f"  {word}", style), (f"  {clock(time.time() - at['since'])}" if at and at["since"] else "", "dim")]]
        if "state" in item:
            icon, word, style = LOOKS.get(item["state"], ("?", item["state"], ""))
            name = clean(item["name"])
            return [[(f"{icon or spin} ", style if style != "dim" else agent(name)), (pad(name, 16), f"bold {agent(name)}"), (word, style)],
                    [("  ", ""), (doing(item) or f"{item['done']} accepted", "dim")]]
        ready = item["installed"]
        return [[("● " if ready else "○ ", agent(item["name"]) if ready else "dim"), (pad(item["label"], 16), f"bold {agent(item['name'])}" if ready else ""),
                 ("ready" if ready else "not connected", "green" if ready else "yellow")],
                [("  ", ""), (", ".join(item["skills"][:3]), "dim")]]

    # --- the right side -----------------------------------------------------------
    def detail(self, item: dict | None, snap: dict, width: int) -> list[Line]:
        if not item:
            return [[("No run yet. Give Noctis a goal, and its to-do list shows up here.", "dim")]] if self.tab == "tasks" else []
        return self._task(item, snap, width) if self.tab == "tasks" else self._agent(item, snap, width)

    def _task(self, t: dict, snap: dict, width: int) -> list[Line]:
        icon, word, style, at = task_state(t, snap)
        name = clean(t["assignee"])
        mine = [e for e in snap["entries"] if e.get("task_id") == t["id"]]
        out: list[Line] = [[(clean(t["title"]), "bold")], [(word, f"bold {style}"), ("  by ", "dim"), (name, f"bold {agent(name)}"),
                           (f"  after {', '.join(t['needs'])}" if t.get("needs") else "", "dim")]]
        if at and doing(at):
            out += [[], [("▏ ", agent(name)), ("right now  ", "dim"), (doing(at), "")]]
        out += [[], [("What it was asked", "bold")], *[[(l, "")] for l in wrap(t.get("instructions", ""), width, 12)]]
        if t.get("files"):
            out += [[], [("Changed", "bold")], *[[(clean(f), "cyan")] for f in t["files"]]]
        out += [[], [("History", "bold")]]
        for e in mine:
            if e["kind"] != "step":
                out += [l[1:] if l and l[0][0] == "  " else l for l in event_lines(e, width, {t["id"]: t["title"]})]
        return out

    def _agent(self, a: dict, snap: dict, width: int) -> list[Line]:
        facts = next((k for k in self.known if k["name"] == a["name"]), None)
        out: list[Line] = [[(facts["label"] if facts else clean(a["name"]), f"bold {agent(a['name'])}")]]
        if "state" in a:
            _, word, style = LOOKS.get(a["state"], ("", a["state"], ""))
            since = f" for {clock(time.time() - a['since'])}" if a["state"] in BUSY and a["since"] else ""
            out += [[(word, f"bold {style}"), (since, "dim")]]
            if a["state"] in BUSY and a["task"]:
                out += [[], [("▏ ", agent(a["name"])), (f"{a['task']} ", "dim"), (clean(a["title"]), "bold")], [("▏ ", agent(a["name"])), (doing(a), "")]]
            if a["state"] == "out":
                out += [[], *[[(l, "yellow")] for l in wrap(doing(a), width)]]
                if facts:
                    out += [[], [("Sign in again", "bold")], *[[(l, "dim")] for l in wrap(facts["how"], width)], [("$ ", "dim"), (facts["signin"], "cyan")]]
            steps = [e for e in snap["entries"] if e["actor"] == a["name"] and e["kind"] in ("step", "note")]
            if steps:
                first = snap["entries"][0]["at"]
                out += [[], [("What it did", "bold")], *[[(f"{clock(e['at'] - first):>5}  ", "dim"), (clean(e["text"]), "")] for e in reversed(steps[-60:])]]
            return out
        if a["installed"]:
            out += [[("ready on this computer", "green")], [], [("Good at " + ", ".join(a["skills"]), "")], []]
            return out + [*[[(l, "dim")] for l in wrap("Not signed in? " + a["how"], width)], [("$ ", "dim"), (a["signin"], "cyan")]]
        return out + [[("not connected", "yellow")], [], [("1. Install it", "bold")], [("$ ", "dim"), (a["install"], "cyan")], [], *[[(l, "bold")] for l in wrap("2. " + a["how"], width)],
                      [("$ ", "dim"), (a["signin"], "cyan")], [], [("More: ", "dim"), (a["docs"], "")],
                      *([[], [("Press Enter to install it now.", "yellow")]] if self.setup else [])]

    # --- drawing ------------------------------------------------------------------
    def frame(self, snap: dict, size: tuple[int, int]) -> list[Line]:
        width, height = size
        items = self.items(snap)
        self.at[self.tab] = at = max(0, min(self.at[self.tab], len(items) - 1))
        done = sum(t["status"] == "done" for t in snap["tasks"])
        counts = {"tasks": f"Tasks {done}/{len(snap['tasks'])}" if snap["tasks"] else "Tasks", "agents": "Agents"}
        head: Line = [(" ", ""), ("◖••◗", "#1c2839 _ffc76b"), (" Noctis   ", "bold")]
        self.tabs = []
        for t in TABS:
            x = sum(width_of(p) for p, _ in head)
            head += [(f" {counts[t]} ", "reverse bold" if t == self.tab else "dim"), (" ", "")]
            self.tabs.append((x, x + len(counts[t]) + 2, t))
        head += [("  " + clean(snap["goal"]), "dim")]
        side = min(46, max(30, width * 2 // 5)) if width >= 80 else width - 2
        rows: list[Line] = []
        self.hits = {}
        spin, room = SPIN[int(time.time() * 10) % len(SPIN)], height - 5
        first = max(0, min(at - room // 6, len(items) - room // 3))
        for i, item in enumerate(items[first:], first):
            for l in self._row(item, snap, spin, side - 4):
                self.hits[len(rows) + 2] = i
                rows.append([("▌ " if i == at else "  ", agent(item.get("assignee") or item.get("name")) if i == at else ""), *l])
            rows.append([])
        body = self.detail(items[at] if items else None, snap, max(20, width - side - 5) if width >= 80 else width - 4)
        if width >= 80:
            self.scroll = max(0, min(self.scroll, len(body) - room))
            body = body[self.scroll:]
            lines = [[*fill(rows[y] if y < len(rows) else [], side), (" │ ", "dim"), *(body[y] if y < len(body) else [])] for y in range(room)]
        else:  # narrow: the list above, the chosen one below
            top = min(len(rows), room // 2)
            self.hits = {y: i for y, i in self.hits.items() if y < top + 2}
            self.scroll = max(0, min(self.scroll, len(body) - (room - top - 1)))
            lines = [*rows[:top], [("─" * width, "dim")], *[[("  ", ""), *l] for l in body[self.scroll:]]][:room]
            lines += [[]] * (room - len(lines))
        name = clean(items[at]["name"]) if items and self.tab == "agents" and "state" in items[at] else ""
        foot = self.field.line(f"Write to {name or 'every agent'}", width - 4) if self.send else [(self.note, "yellow")]
        hint = "↑↓ or click to choose · Tab switches · PgUp PgDn scroll · Esc goes back"
        return [head, [("─" * width, "dim")], *lines, [(" ", ""), *foot], [("  " + hint, "dim")]]

    # --- keys -----------------------------------------------------------------------
    def handle(self, event: tuple, snap: dict) -> str | None:
        """Take one key or click. Returns "close", a command to run, or None to go on."""
        kind, items = event[0], self.items(snap)
        old = (self.tab, self.at[self.tab])
        if kind == "click":
            x, y = event[1:]
            self.tab = next((t for a, b, t in self.tabs if y == 0 and a <= x < b), self.tab)
            if y in self.hits and (x < 46 or len(self.hits) and self.tab):
                self.at[self.tab] = self.hits[y] if old[0] == self.tab else self.at[self.tab]
        elif kind == "wheel":
            self.scroll += 3 * event[1]
        elif kind == "text" and self.send:
            self.field.feed(event[1])
        elif kind == "text":
            if event[1] in ("q", "Q"):
                return "close"
            self.at[self.tab] += {"j": 1, "k": -1}.get(event[1], 0)
        elif kind == "key":
            key = event[1]
            if key in ("esc", "stop"):
                if key == "esc" and self.field.text:
                    self.field.text = ""
                    return None
                return "close"
            if key in ("tab", "backtab", "left", "right"):
                self.tab = TABS[1 - TABS.index(self.tab)]
            elif key in ("up", "down"):
                self.at[self.tab] += 1 if key == "down" else -1
            elif key in ("pageup", "pagedown"):
                self.scroll += 10 if key == "pagedown" else -10
            elif key == "erase":
                self.field.feed("\x7f")
            elif key == "enter" and self.send:
                item = items[self.at[self.tab]] if items else {}
                for text in self.field.feed("\n"):
                    if text:
                        self.send(text, item["name"] if self.tab == "agents" and "state" in item else "")
            elif key == "enter" and self.setup and self.tab == "agents" and items:
                item = items[self.at[self.tab]]
                if "state" not in item:
                    return item["signin"] if item["installed"] else item["install"]
        self.at[self.tab] = max(0, min(self.at[self.tab], len(self.items(snap)) - 1))
        if (self.tab, self.at[self.tab]) != old:
            self.scroll = 0
        return None

    def show(self, screen: Screen, keys: Keys, alive: Callable[[], bool] = lambda: True) -> str:
        with FullScreen(screen) as full:
            while alive():
                snap = self.news()
                full.draw(self.frame(snap, screen.size))
                for event in keys.events(0.1):
                    said = self.handle(event, snap)
                    if said:
                        return said
        return "close"
