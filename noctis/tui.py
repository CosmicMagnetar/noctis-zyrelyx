"""Live terminal view of a run: `python -m noctis watch --board FILE`.

Shows a desk per harness (state, task, latest note), the task board, CPU use
and the log, refreshing as the whiteboard file changes. Press q to quit.
"""

from __future__ import annotations

import curses
import time

from .view import load, snapshot

ICON = {"idle": "·", "working": "▶", "handing in": "↑", "waiting": "…", "sent back": "↺", "done": "✓", "failed": "✗", "being checked": "?", "out": "–"}
COLOR = {"working": 1, "handing in": 1, "waiting": 3, "sent back": 3, "done": 2, "failed": 4, "being checked": 3, "out": 4}


def render_lines(snap: dict, width: int = 100) -> list[tuple[str, int]]:
    """The screen as (text, color) lines; kept separate from curses so it can be tested."""
    w = max(40, width)
    out: list[tuple[str, int]] = []
    cpu = "?" if snap["cpu"] is None else f"{snap['cpu']:.0f}%"
    out.append((f" NOCTIS{'  (demo: scripted stand-ins)' if snap['demo'] else ''}  goal: {snap['goal']}"[:w], 5))
    out.append((f" CPU {cpu}{'   queuing one at a time' if snap['throttled'] else ''}   manager: {snap['manager']['state']}"[:w], 3 if snap["throttled"] else 0))
    out.append(("─" * w, 0))
    for d in snap["desks"]:
        head = f" {ICON.get(d['state'], '?')} {d['name']:<12} {d['state']:<14} {d['task'] or '':<4} {d['title']}"
        out.append((head[:w], COLOR.get(d["state"], 0)))
        out.append((("     " + " ".join(d["last"].split()))[:w], 0))
    out.append(("─" * w, 0))
    out.append((" TASKS", 5))
    for t in snap["tasks"]:
        out.append((f"  {t['id']:<4} {t['status']:<10} {t['assignee']:<12} {t['title']}"[:w], COLOR.get({"done": "done", "failed": "failed", "sent_back": "sent back", "claimed": "working"}.get(t["status"], ""), 0)))
    out.append(("─" * w, 0))
    out.append((" WHITEBOARD", 5))
    for e in snap["entries"]:
        tag = f"[{e['task_id']}]" if e.get("task_id") else ""
        out.append((f"  {e['seq']:>3} {e['actor']:<12} {e['kind']:<9}{tag:<5} {' '.join(e['text'].split())}"[:w], 0))
    return out


def _loop(scr, path: str, interval: float) -> None:
    curses.curs_set(0)
    scr.nodelay(True)
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        for i, c in enumerate([curses.COLOR_CYAN, curses.COLOR_GREEN, curses.COLOR_YELLOW,
                               curses.COLOR_RED, curses.COLOR_MAGENTA], start=1):
            curses.init_pair(i, c, -1)
    while True:
        h, w = scr.getmaxyx()
        lines = render_lines(snapshot(load(path)), w - 1)
        head = lines
        if len(lines) > h - 1:  # keep the desks on top and the newest log lines at the bottom
            top = next(i for i, l in enumerate(lines) if l[0] == " WHITEBOARD") + 1
            room = max(0, h - 1 - top)
            head = lines[:top][: h - 1] + (lines[-room:] if room else [])
        scr.erase()
        for y, (text, color) in enumerate(head[: h - 1]):
            try:
                scr.addstr(y, 0, text, curses.color_pair(color) | (curses.A_BOLD if color == 5 else 0))
            except curses.error:
                pass
        scr.addstr(h - 1, 0, " q quit"[: w - 1], curses.A_DIM)
        scr.refresh()
        end = time.time() + interval
        while time.time() < end:
            if scr.getch() in (ord("q"), 27):
                return
            time.sleep(0.05)


def watch(path: str, interval: float = 0.5) -> None:
    curses.wrapper(_loop, path, interval)
