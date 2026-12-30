"""`noctis` with no arguments: a prompt to give goals to, one after another.

A goal typed here goes through the same `noctis run` as everywhere else. The slash commands
only set its options, and look at or take over what it made.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys

from .app import new_board
from .browse import Browser
from .companion import Room, card, greet, shown
from .harnesses import detect, roster
from .logo import banner, name
from .term import Keys, Line, Screen, agent, clean, frame, interactive, paint
from .view import load, snapshot
from .workspace import merge_result

HELP = [
    ("/check CMD", "command that must pass before work is accepted; /check off clears it"),
    ("/tasks", "the last run's to-do list: click a task to see everything about it"),
    ("/agents", "every agent, and how to connect the ones that aren't; /agents NAMES uses only those"),
    ("/brain NAME", "who plans and reviews: an agent, or rules (no model)"),
    ("/model NAME=MODEL", "give an agent a different model"),
    ("/demo", "see a run with scripted stand-ins, no AI used"),
    ("/diff", "what the last run changed"),
    ("/merge", "merge the last result into your branch"),
    ("/office", "the last run in the app window; during a run, live"),
    ("/app", "open the Noctis app on this project"),
    ("/pet", "visit Noctis: pet it, feed it a star, ask how things are; /pet off hides it"),
    ("/help", "this list"),
    ("/quit", "leave (or Ctrl+D)"),
]


def _git(cwd: str, *args: str) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, errors="replace",
                              stdin=subprocess.DEVNULL)
    except OSError as e:
        return subprocess.CompletedProcess(args, 127, "", str(e))


def suggest_check(cwd: str) -> str:
    """A test command this project looks like it has. Only ever suggested, never run unasked."""
    def has(name):
        return os.path.exists(os.path.join(cwd, name))
    try:
        with open(os.path.join(cwd, "package.json"), encoding="utf-8") as f:
            if "no test specified" not in json.load(f)["scripts"]["test"]:
                return "npm ci && npm test" if has("package-lock.json") else "npm install && npm test"
    except (OSError, ValueError, KeyError, TypeError):
        pass
    if has("Cargo.toml"):
        return "cargo test"
    if has("go.mod"):
        return "go test ./..."
    if has("pytest.ini") or has("conftest.py"):
        return "pytest -q"
    if has("tests/__init__.py") or has("tests") and has("pyproject.toml"):
        return "python3 -m unittest discover"
    try:
        if any(re.fullmatch(r"test\w*\.py", n) for n in os.listdir(cwd)):
            return "python3 -m unittest"
    except OSError:
        pass
    return ""


class Session:
    def __init__(self, run, cwd: str = "."):
        self.run = run  # takes the arguments of `noctis run`, returns (exit code, parsed options)
        self.cwd = os.path.abspath(cwd)
        self.screen = Screen()
        self.found = [h.name for h in detect()]
        self.agents = list(self.found)
        self.brain = "claude" if "claude" in self.found else "rules"
        self.check, self.models, self.last = "", {}, None
        self._typed = ""  # keys pressed while the welcome was still moving

    def say(self, *lines: Line) -> None:
        for l in lines:
            print(paint(l, self.screen.size[0] - 1, self.screen.color))

    def tell(self, text: str, style: str = "") -> None:
        self.say([("  " + text, style)])

    def react(self, mood: str, text: str, style: str = "") -> None:
        """Say something with the face beside it, or as a plain line where there is no room for one."""
        if not shown(self.screen):
            return self.tell(text, style)
        self.say([], *card(mood, text, 1.0, self.screen.size[0]))

    # --- what the user sees -------------------------------------------------
    def status(self) -> None:
        self.say(*[[("  ", ""), *l] for l in self.settings()])

    def settings(self) -> list[Line]:
        def row(name, value, extra="", style=""):
            value = value if isinstance(value, list) else [(value, style)]
            return [(f"{name:<9}", "dim"), *value, (f"  {extra}" if extra else "", "dim")]
        team = [p for n in self.agents for p in (("● ", agent(n)), (n + "   ", f"bold {agent(n)}"))]
        top = _git(self.cwd, "rev-parse", "--verify", "-q", "HEAD").returncode == 0
        branch = _git(self.cwd, "branch", "--show-current").stdout.strip() if top else ""
        hint = suggest_check(self.cwd)
        away = [a["label"] for a in roster() if not a["installed"]]
        out = [row("agents", team or "none found"),
               *([row("", ", ".join(away), "not connected, /agents shows how", "dim")] if away else []),
               row("planner", self.brain, "" if self.brain != "rules" else "splits work by skill, no model"),
               row("check", self.check or "none yet", "" if self.check else f"/check {hint or 'CMD'} has work tested before it is accepted",
                   "green" if self.check else "yellow"),
               row("folder", self.cwd.replace(os.path.expanduser("~"), "~", 1), f"on {branch}" if branch else "")]
        if not top:
            out.append([("No git commit here, so agents would share this folder and could overwrite each other.", "yellow")])
        return out

    def welcome(self) -> None:
        wide = self.screen.size[0] - 1
        under = [("One goal for all your coding agents.", "bold")], [("Nothing is accepted until your own tests pass.", "dim")]

        def head(face="happy"):
            return [[], *[[("   ", ""), *l] for l in (banner(*under, face=face) if wide >= 64 else name())], []]
        if interactive() and shown(self.screen):
            self._typed = greet(self.screen, head)
        self.say(*head(), *frame(self.settings(), min(wide, 104)))
        if not self.found:
            self.tell("Install Claude Code, Codex, Gemini CLI, OpenCode or Aider to begin, or type /demo.", "yellow")
        self.say([("    Type a goal, or /demo to see one.  /tasks  /agents  /office  /pet  /help", "dim")])

    def loop(self) -> int:
        self._completion()
        self.welcome()
        while True:
            print()
            try:
                text = self._ask()
            except EOFError:
                print()
                return 0
            except KeyboardInterrupt:
                print()
                self.tell("Ctrl+D or /quit leaves.", "dim")
                continue
            if text in ("/quit", "/exit", "exit", "quit"):
                return 0
            try:
                self.handle(text)
            except KeyboardInterrupt:
                print()

    def _ask(self) -> str:
        typed, self._typed = self._typed, ""
        if "\x03" in typed:
            raise KeyboardInterrupt
        first, enter, _ = typed.replace("\r", "\n").partition("\n")
        first = "".join(c for c in first if c.isprintable())
        if enter and first:
            self.tell(f"› {first}")
            return first.strip()
        try:
            import readline
        except ImportError:
            return (first + input("› " + first)).strip()
        readline.set_startup_hook((lambda: readline.insert_text(first)) if first else None)
        try:
            return input("› ").strip()
        finally:
            readline.set_startup_hook(None)

    def _completion(self) -> None:
        try:
            import readline
        except ImportError:
            return  # Windows: the prompt works, without history
        names = [h.split()[0] for h, _ in HELP]

        def complete(text, n):
            line = readline.get_line_buffer()
            options = names if line == text else [*self.found, "all", "rules", "off"] if line.startswith("/") else []
            return ([o for o in options if o.startswith(text)] + [None])[n] if text else None

        readline.set_completer(complete)
        readline.set_completer_delims(" ")
        libedit = "libedit" in (readline.__doc__ or "")
        readline.parse_and_bind("bind ^I rl_complete" if libedit else "tab: complete")
        # an Esc meant for a view that had just closed must not swallow the slash and turn a command into a goal
        readline.parse_and_bind('bind "^[/" ed-insert' if libedit else r'"\e/": self-insert')

    # --- commands -----------------------------------------------------------
    def handle(self, text: str) -> None:
        if not text:
            return
        if not text.startswith("/"):
            return self.goal(text)
        name, _, rest = text[1:].partition(" ")
        fn = getattr(self, f"do_{name}", None)
        if fn:
            return fn(rest.strip())
        close = difflib.get_close_matches("/" + name, [h.split()[0] for h, _ in HELP], 1)
        self.react("surprised", f"No command /{clean(name)}." + (f" Did you mean {close[0]}?" if close else " /help lists them."), "yellow")

    def goal(self, text: str) -> None:
        if not self.agents:
            return self.tell("No agents to run. /demo works without any.", "yellow")
        args = ["--cwd", self.cwd, "--brain", self.brain]
        for a in self.agents:
            args += ["--harness", a]
        for name, model in self.models.items():
            args += ["--model", f"{name}={model}"]
        self._start([*args, *(["--check", self.check] if self.check else [])], text)

    def _start(self, args: list[str], goal: str) -> None:
        board = new_board()
        code, options = self.run([*args, "--board", board, "--", goal])
        if code == 2 or not os.path.exists(board):
            return
        with open(board, encoding="utf-8") as f:
            final = next((e for e in reversed(json.load(f)["entries"]) if e["kind"] == "final"), None)
        branch = final["data"].get("branch") if final else None
        self.last = {"board": board, "branch": branch, "cwd": options.cwd, "demo": options.demo}
        self.tell("/diff shows the change, /merge takes it, /office plays the run back." if branch
                  else "/office plays the run back.", "dim")

    def do_help(self, _) -> None:
        self.say(*[[("  ", ""), (f"{name:<20}", "cyan"), (what, "")] for name, what in HELP],
                 [], [("  Anything else is a goal. While it runs you can write to the agents.", "dim")])

    def do_demo(self, rest) -> None:
        self._start(["--demo"], rest or "Add a CSV export to the members page")

    def do_check(self, rest) -> None:
        if rest:
            self.check = "" if rest == "off" else rest
        self.status()
        if rest:
            self.react("wink" if self.check else "worried", "I'll run that on every piece of work." if self.check
                       else "Without a check I can only go by what the agents say.")

    def do_agents(self, rest) -> None:
        names = rest.replace(",", " ").split()
        if not names:
            return self.browse("agents")
        unknown = [n for n in names if n not in self.found and n != "all"]
        if unknown:
            return self.tell(f"Not installed: {clean(', '.join(unknown))}. Found: {', '.join(self.found) or 'none'}.", "yellow")
        if names:
            self.agents = list(self.found) if "all" in names else [n for n in self.found if n in names]
            if self.brain not in (*self.agents, "rules"):
                self.brain = self.agents[0]
        self.status()

    def do_tasks(self, _) -> None:
        self.browse("tasks")

    def browse(self, tab: str) -> None:
        snap = snapshot(load(self.last["board"] if self.last else ""))
        with Keys() as keys:
            command = Browser(lambda: snap, tab, setup=True).show(self.screen, keys)
        if command == "close":
            return
        self.say([("  $ ", "dim"), (command, "cyan")])
        try:
            if input("  Run this command now? [y/N] ").strip().lower() not in ("y", "yes"):
                return
        except EOFError:
            return
        subprocess.run(command, shell=True)
        before, self.found = self.found, [h.name for h in detect()]
        new = [n for n in self.found if n not in before]
        self.agents += new
        self.tell(f"{', '.join(new)} is connected." if new else "Done.", "green")

    def news(self) -> str:
        """How things stand, in a sentence."""
        team = f"{len(self.agents)} {'agent is' if len(self.agents) == 1 else 'agents are'} ready" if self.agents else "No agents connected yet"
        check = f"your check is {clean(self.check)}" if self.check else "there's no check yet"
        last = "" if not self.last else " The last run left work to merge." if self.last["branch"] else " The last run left nothing to merge."
        return f"{team}, and {check}.{last}"

    def do_pet(self, rest) -> None:
        if rest in ("off", "on"):
            os.environ["NOCTIS_PET"] = rest
            return self.tell("Noctis keeps out of sight. /pet on brings it back.", "dim") if rest == "off" else self.react("happy", "I'm back!")
        if not interactive() or not shown(self.screen, 16):
            return self.tell("Noctis needs a colour terminal of at least 64 by 16, and /pet on.", "yellow")
        with Keys() as keys:
            Room(self.news()).show(self.screen, keys)
        self.react("happy", "Come back any time.")

    def do_app(self, _) -> None:
        subprocess.Popen([sys.executable, "-m", "noctis", "app", "--idle", self.cwd], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        self.tell("Opening the Noctis app.")

    def do_brain(self, rest) -> None:
        if rest and rest not in (*self.agents, "rules"):
            return self.tell(f"The planner can be {', '.join([*self.agents, 'rules'])}.", "yellow")
        self.brain = rest or self.brain
        self.status()

    def do_model(self, rest) -> None:
        name, eq, model = rest.partition("=")
        if not eq or name not in self.found:
            return self.tell("Like this: /model claude=sonnet. Leave the model out to go back to the default.", "yellow")
        self.models.pop(name, None)
        if model:
            self.models[name] = model
        self.tell(f"{name} uses {clean(model) or 'its default model'}.")

    def _result(self) -> dict | None:
        if not (self.last and self.last["branch"]):
            self.tell("No finished work yet in this session.", "yellow")
            return None
        return self.last

    def do_diff(self, _) -> None:
        last = self._result()
        if last:
            subprocess.run(["git", "diff", f"HEAD...{last['branch']}", "--"], cwd=last["cwd"])

    def do_merge(self, _) -> None:
        last = self._result()
        if not last:
            return
        ok, text = merge_result(last["cwd"], last["branch"])
        self.react("stars" if ok else "worried", "Merged into the demo's throwaway project." if ok and last["demo"] else clean(text), "green" if ok else "yellow")

    def do_office(self, _) -> None:
        if not self.last:
            return self.tell("Nothing to show yet. Run a goal or /demo first.", "yellow")
        from .server import open_office
        self.tell(f"Office: {open_office(self.last['board'], replay=True)}")
