"""Noctis command line.

  python -m noctis detect                      list the harnesses installed here
  python -m noctis run "goal" [options]        plan, confirm, run, check
  python -m noctis watch --board FILE          live terminal view of a run
  python -m noctis serve --board FILE          the app with the 3D office (http://127.0.0.1:8765)
  python -m noctis board show --board FILE     print a whiteboard
  python -m noctis board note --board FILE --as NAME [--task ID] "text"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

from .cpu import CpuMonitor
from .harnesses import demo_harnesses, detect
from .manager import HarnessBrain, Manager, ProviderBrain, RuleBrain
from .providers import BudgetExceeded, ProviderError, TokenBudget, make_provider
from .whiteboard import Entry, Whiteboard


def _print_entry(e: Entry) -> None:
    tag = f"[{e.task_id}]" if e.task_id else ""
    text = " ".join(e.text.split())
    text = text if len(text) < 140 else text[:137] + "..."
    print(f"{e.seq:>3} {e.actor:<12} {e.kind:<9}{tag:<5} {text}", flush=True)


def _models(pairs: list[str]) -> dict[str, str]:
    out = {}
    for p in pairs or []:
        name, _, model = p.partition("=")
        if model:
            out[name] = model
    return out


def cmd_detect(a) -> int:
    found = detect()
    if not found:
        print("No known harnesses found on PATH (claude, codex, gemini, aider, opencode).")
        print("Try the demo: python -m noctis run \"your goal\" --demo")
        return 1
    for h in found:
        print(f"{h.name:<9} {', '.join(h.skills)}")
    return 0


def cmd_run(a) -> int:
    harnesses = demo_harnesses() if a.demo else detect(_models(a.model))
    if a.harness:
        harnesses = [h for h in harnesses if h.name in a.harness]
    if not harnesses:
        print("error: no harnesses to run. Install one (e.g. Claude Code) or pass --demo.", file=sys.stderr)
        return 2

    budget = TokenBudget(a.token_cap)
    if a.brain == "rules":
        brain = RuleBrain()
    elif a.brain.startswith("api:"):
        try:
            kw = {"model": a.brain_model} if a.brain_model else {}
            brain = ProviderBrain(make_provider(a.brain[4:], budget, **kw))
        except ProviderError as e:
            print(f"error: {e}", file=sys.stderr)
            return 2
    else:
        match = [h for h in harnesses if h.name == a.brain]
        if not match:
            print(f"error: brain {a.brain!r} is not one of the harnesses in this run", file=sys.stderr)
            return 2
        brain = HarnessBrain(match[0], a.cwd)

    board_path = a.board or os.path.join("runs", time.strftime("board-%Y%m%d-%H%M%S.json"))
    board = Whiteboard(board_path)
    board.subscribe(_print_entry)
    mgr = Manager(harnesses, board, brain, CpuMonitor(a.cpu_limit), max_parallel=a.max_parallel,
                  cwd=a.cwd, ask=None if a.yes else input)
    print(f"Harnesses: {', '.join(h.name for h in harnesses)} | brain: {brain.name} | board: {board_path}")
    if a.ui:
        import threading
        from .server import serve
        srv = serve(board_path, port=a.port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"Office: http://127.0.0.1:{a.port}   Terminal view: python -m noctis watch --board {board_path}")
    try:
        final = mgr.run(a.goal)
    except (BudgetExceeded, ProviderError) as e:
        board.post("manager", "error", str(e))
        print(f"run stopped: {e}", file=sys.stderr)
        return 1
    if final is None:
        return 1
    print("\n=== Result ===\n" + final)
    if a.ui and a.hold:
        try:
            print("Office still open; Ctrl+C to close.")
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    if budget.used:
        print(f"\nAPI tokens used by the manager: {budget.used} of {budget.cap}")
    return 0 if all(t.status == "done" for t in board.tasks.values()) else 1


def cmd_watch(a) -> int:
    from .tui import watch
    watch(a.board)
    return 0


def cmd_serve(a) -> int:
    from .server import serve
    srv = serve(a.board, a.host, a.port)
    print(f"Noctis office: http://{a.host}:{a.port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_board(a) -> int:
    if a.action == "note":
        Whiteboard.append_note(a.board, a.as_, " ".join(a.text), a.task)
        return 0
    with open(a.board) as f:
        data = json.load(f)
    print(f"Goal: {data['goal']}")
    for t in data["tasks"]:
        print(f"  {t['id']} [{t['status']}] {t['title']} -> {t['assignee']}")
    for e in data["entries"]:
        _print_entry(Entry(**e))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="noctis", description="Runs your installed coding harnesses as one team.")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("detect", help="list installed harnesses").set_defaults(fn=cmd_detect)

    r = sub.add_parser("run", help="plan a goal across harnesses and run it")
    r.add_argument("goal")
    r.add_argument("--demo", action="store_true", help="use two stand-in harnesses (no installs needed)")
    r.add_argument("--harness", action="append", help="only use this harness (repeatable)")
    r.add_argument("--model", action="append", metavar="HARNESS=MODEL", help="give a harness a different model")
    r.add_argument("--brain", default="rules",
                   help="who plans and reviews: rules, a harness name (e.g. claude), or api:gemini / api:openrouter")
    r.add_argument("--brain-model", help="model id for an api: brain (any OpenRouter or Gemini model)")
    r.add_argument("--token-cap", type=int, default=20000, help="cap on API tokens for an api: brain")
    r.add_argument("--cpu-limit", type=float, default=85.0, help="stop running side by side above this CPU %%")
    r.add_argument("--max-parallel", type=int, default=2)
    r.add_argument("--cwd", default=".", help="folder the harnesses work in")
    r.add_argument("--board", help="whiteboard file (default runs/board-<time>.json)")
    r.add_argument("--yes", action="store_true", help="skip the confirm questions")
    r.add_argument("--ui", action="store_true", help="also open the 3D office app while the run goes")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--hold", action="store_true", help="keep the app open after the run until Ctrl+C")
    r.set_defaults(fn=cmd_run)

    w = sub.add_parser("watch", help="live terminal view of a whiteboard")
    w.add_argument("--board", required=True)
    w.set_defaults(fn=cmd_watch)

    s = sub.add_parser("serve", help="the app with the 3D office")
    s.add_argument("--board", required=True)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_serve)

    b = sub.add_parser("board", help="show a whiteboard or add a note to it")
    b.add_argument("action", choices=["show", "note"])
    b.add_argument("text", nargs="*")
    b.add_argument("--board", required=True)
    b.add_argument("--as", dest="as_", default="user")
    b.add_argument("--task")
    b.set_defaults(fn=cmd_board)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
