"""Noctis command line.

  python -m noctis                             a prompt to give goals to (start here)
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
import secrets
import signal
import subprocess
import sys
import tempfile
import time

from .cpu import CpuMonitor
from .harnesses import demo_harnesses, detect
from .manager import HarnessBrain, Manager, ProviderBrain, RuleBrain
from . import term
from .providers import BudgetExceeded, ProviderError, TokenBudget, make_provider
from .whiteboard import Entry, Whiteboard
from .workspace import GitError, open_workspace

DEMO_CHECK = "python -m unittest -q"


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


def demo_project() -> str:
    """A throwaway git repository for the stand-ins to work in."""
    path = tempfile.mkdtemp(prefix="noctis-demo-")
    with open(os.path.join(path, "README.md"), "w", encoding="utf-8") as f:
        f.write("# Club site\n")
    with open(os.path.join(path, "test_site.py"), "w", encoding="utf-8") as f:
        f.write("import unittest\n\n\nclass Site(unittest.TestCase):\n    def test_starts(self):\n        pass\n")
    who = ["-c", "user.name=Noctis", "-c", "user.email=noctis@localhost", "-c", "commit.gpgsign=false"]
    try:
        for args in (["init", "-q"], ["add", "-A"], [*who, "commit", "-q", "-m", "start"]):
            subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        pass  # no git: the demo still runs, in a plain folder
    return path


def cmd_detect(a) -> int:
    found = detect()
    if not found:
        print("No known harnesses found on PATH (claude, codex, gemini, aider, opencode).")
        print("Try the demo: python -m noctis run \"your goal\" --demo")
        return 1
    for h in found:
        print(f"{h.name:<9} {', '.join(h.skills)}")
    return 0


def cmd_app(a) -> int:
    from .app import install, open_app
    if a.install:
        where = install()
        print(f"Added {where}" if where else "Start it with: noctis app")
        return 0
    return open_app(a.folder or "", a.port, not a.no_window, a.idle)


def cmd_run(a) -> int:
    if os.environ.get("NOCTIS_APP"):  # the app's Stop button arrives as Ctrl+C, also where a shell had switched that off
        signal.signal(getattr(signal, "SIGBREAK", signal.SIGINT), signal.default_int_handler)
    if a.demo:
        harnesses = demo_harnesses(a.demo_delay)
        a.cwd, a.check = demo_project(), DEMO_CHECK
    else:
        harnesses = detect(_models(a.model))
    if not os.path.isdir(a.cwd):
        print(f"error: no such folder: {a.cwd}", file=sys.stderr)
        return 2
    if a.harness:
        missing = set(a.harness) - {h.name for h in harnesses}
        if missing:
            print(f"error: not installed: {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
        harnesses = [h for h in harnesses if h.name in a.harness]
    for h in harnesses:
        h.timeout = a.timeout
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

    run_id = f"{time.strftime('%m%d-%H%M%S')}-{secrets.token_hex(2)}"  # two runs may start in the same second
    board_path = a.board or os.path.join("runs", f"board-{run_id}.json")
    board = Whiteboard(board_path)
    board.demo = a.demo
    pretty = term.interactive() and not a.plain
    if not pretty:
        board.subscribe(_print_entry)
    try:
        work = open_workspace(a.cwd, run_id, shared=a.shared)
    except GitError as e:
        print(f"error: couldn't make a separate copy to work in: {e}\n"
              "Pass --shared to let the agents work in the folder itself.", file=sys.stderr)
        return 2
    mgr = Manager(harnesses, board, brain, CpuMonitor(a.cpu_limit), max_parallel=a.max_parallel,
                  ask=None if a.yes else input, check=a.check, workspace=work)
    if not pretty:
        print(f"Harnesses: {', '.join(h.name for h in harnesses)} | brain: {brain.name} | board: {board_path}")
    if work.branch and not pretty:
        print(f"Each task works in its own copy; accepted work goes to {work.branch}")
    elif not work.branch:
        print(f"All harnesses share {work.cwd} (not a git repository, or --shared), so they can overwrite each other")
    if not a.check:
        print("No --check command given, so finished work is judged without running anything")
    if a.ui:
        import threading
        from .server import serve
        srv = serve(board_path, port=a.port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"Office: http://127.0.0.1:{a.port}   Terminal view: python -m noctis watch --board {board_path}")
    try:
        if pretty:
            from .tui import LiveRun
            final = LiveRun().run(mgr, a.goal, ask=not a.yes)
        else:
            final = mgr.run(a.goal)
    except (BudgetExceeded, ProviderError) as e:
        board.post("manager", "error", str(e))
        print(f"run stopped: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Stopped." if pretty else "\nStopping the harnesses...", file=sys.stderr)
        mgr.stop()
        board.post("user", "error", "Run stopped; unfinished work stays on its noctis/ branch")
        return 130
    if final is None:
        return 1
    if not pretty:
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
    return 0 if mgr.succeeded else 1


def cmd_watch(a) -> int:
    from .tui import watch
    if not os.path.exists(a.board):
        print(f"error: no such whiteboard: {a.board}", file=sys.stderr)
        return 2
    watch(a.board)
    return 0


def cmd_session(p: argparse.ArgumentParser) -> int:
    if not term.interactive():
        p.print_help()
        return 2
    from .session import Session

    def run(args: list[str]):
        a = p.parse_args(["run", *args])
        return cmd_run(a), a

    return Session(run).loop()


def cmd_serve(a) -> int:
    from .server import serve
    srv = serve(a.board, a.host, a.port)
    print(f"Noctis office: http://{a.host}:{a.port}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_site(a) -> int:
    from .site import build
    print(f"Wrote {build(a.out)}")
    return 0


def cmd_board(a) -> int:
    if not a.board:
        print("error: which whiteboard? Pass --board FILE", file=sys.stderr)
        return 2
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
    sub = p.add_subparsers(dest="cmd")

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
    r.add_argument("--check", metavar="CMD",
                   help="command that must pass before work is accepted, e.g. 'npm test' or 'pytest -q'")
    r.add_argument("--shared", action="store_true", help="work in the folder itself instead of a copy per task")
    r.add_argument("--timeout", type=int, default=900, help="seconds one harness may spend on one try")
    r.add_argument("--demo-delay", type=float, default=1.0, help="seconds the stand-ins pretend to work")
    r.add_argument("--plain", action="store_true", help="plain log lines instead of the live view")
    r.add_argument("--yes", action="store_true", help="skip the confirm questions")
    r.add_argument("--ui", action="store_true", help="also open the 3D office app while the run goes")
    r.add_argument("--port", type=int, default=8765)
    r.add_argument("--hold", action="store_true", help="keep the app open after the run until Ctrl+C")
    r.set_defaults(fn=cmd_run)

    g = sub.add_parser("app", help="open the Noctis app: give goals and watch the agents in a window")
    g.add_argument("folder", nargs="?", help="the project to start with")
    g.add_argument("--port", type=int, default=8765)
    g.add_argument("--no-window", action="store_true", help="only print the address")
    g.add_argument("--idle", action="store_true", help="close by itself once its window is closed and no run is going")
    g.add_argument("--install", action="store_true", help="add Noctis to this computer's apps")
    g.set_defaults(fn=cmd_app)

    w = sub.add_parser("watch", help="live terminal view of a whiteboard")
    w.add_argument("--board", required=True)
    w.set_defaults(fn=cmd_watch)

    s = sub.add_parser("serve", help="the app with the 3D office")
    s.add_argument("--board", required=True)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8765)
    s.set_defaults(fn=cmd_serve)

    o = sub.add_parser("site", help="build the hosted demo page from the runs in examples/")
    o.add_argument("--out", default="public")
    o.set_defaults(fn=cmd_site)

    b = sub.add_parser("board", help="show a whiteboard or add a note to it")
    b.add_argument("action", choices=["show", "note"])
    b.add_argument("text", nargs="*")
    # a harness gets these from its environment, so its command stays short
    b.add_argument("--board", default=os.environ.get("NOCTIS_BOARD"))
    b.add_argument("--as", dest="as_", default=os.environ.get("NOCTIS_NAME") or "user")
    b.add_argument("--task", default=os.environ.get("NOCTIS_TASK_ID"))
    b.set_defaults(fn=cmd_board)

    a = p.parse_args(argv)
    if not a.cmd:
        return cmd_session(p)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
