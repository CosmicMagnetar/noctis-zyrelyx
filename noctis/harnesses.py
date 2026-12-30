"""Adapters for the coding harnesses Noctis drives.

Noctis has no model of its own. It runs harnesses that are already installed
(Claude Code, Codex CLI, Gemini CLI, Aider, OpenCode), each through its own
command-line app, signed in the way the user signed it in. Each adapter knows
how to find the harness, what it is good at, how to hand it one task without a
person at the keyboard, and how to tell why it stopped.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

# What a harness runs to post on the whiteboard. Which board, task and name come from the environment.
NOTE_COMMAND = f"{sys.executable} -m noctis board note"

# Why a run failed. With the first four the harness can't work at all right now,
# so its tasks go to another harness instead of being tried again.
OUT_OF_ACTION = ("limit", "signin", "model", "missing")
_SIGNS = [
    ("model", r"model\b.{0,80}\b(not supported|not found|does not exist|not available|not have access)"),
    ("limit", r"usage limit|rate.?limit|quota|too many requests|\b429\b|hit your .*limit|out of credits|overloaded"),
    ("signin", r"not logged in|log ?in (again|required|to)|please run /login|sign.?in|unauthori[sz]ed|\b40[13]\b|forbidden|"
               r"invalid api key|auth(entication)? (method|failed|error|required)"),
]


def short_error(log: str) -> str:
    """The lines that say what went wrong. Harnesses print the prompt and a whole log before them."""
    lines = list(dict.fromkeys(l.strip() for l in log.splitlines() if l.strip()))[-12:]
    telling = [l for l in lines if re.match(r"(fatal|error)\b", l, re.IGNORECASE)]
    return "\n".join((telling or lines)[-3:])[-600:]


def brief(text: str, most: int = 110) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def _file(path) -> str:
    return os.path.basename(str(path or "").rstrip("/")) or "a file"


def _shell(command) -> str:
    """A step for a command, or nothing when the command only posts a note (the note itself shows up)."""
    command = str(command or "")
    inner = re.match(r"\S*sh -l?c (['\"])(.*)\1$", command, re.DOTALL)
    command = inner.group(2) if inner else command
    return "" if not command.strip() or "noctis board note" in command else f"running {brief(command, 90)}"


def why_failed(text: str) -> str:
    for kind, pattern in _SIGNS:
        if re.search(pattern, text, re.IGNORECASE):
            return kind
    return "crash"


@dataclass
class RunResult:
    ok: bool
    output: str
    error: str
    seconds: float
    kind: str = ""  # when not ok: limit, signin, model, missing, timeout, crash, empty, stopped


@dataclass
class Harness:
    name: str
    binary: str
    skills: list[str]
    model: str | None = None  # optional: give this harness a different model
    timeout: int = 900
    extra_args: list[str] = field(default_factory=list)
    shared_dir: str | None = None  # the whiteboard's folder, for harnesses that sandbox their writes
    check: str | None = None  # the user's own check command, which the harness may run too
    on_step: Callable[[str, str], None] | None = None  # told (where, what) for each step while it works
    streams = False  # does the harness report its steps as it goes?

    def __post_init__(self):
        self._running: set[subprocess.Popen] = set()
        self._lock = threading.Lock()
        self._stopped = False

    def command(self, prompt: str) -> list[str]:  # pragma: no cover - per adapter
        raise NotImplementedError

    def ask_command(self, prompt: str) -> list[str]:
        """Like command(), but for a question (planning, reviewing) that must not change files."""
        return self.command(prompt)

    def parse(self, stdout: str) -> str:
        return stdout.strip()

    def step(self, line: str) -> str:
        """What one line of live output says the harness is doing, or nothing."""
        return ""

    def error_in(self, stdout: str) -> str:
        """An error the harness reported on stdout rather than stderr."""
        return ""

    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def run(self, prompt: str, cwd: str, env: dict | None = None) -> RunResult:
        return self._execute(self.command(prompt), cwd, env)

    def ask(self, prompt: str, cwd: str) -> RunResult:
        return self._execute(self.ask_command(prompt), cwd, None)

    def _execute(self, cmd: list[str], cwd: str, env: dict | None) -> RunResult:
        start = time.time()

        def failed(kind, error):
            return RunResult(False, "", error, time.time() - start, kind)

        with self._lock:
            if self._stopped:
                return failed("stopped", "stopped by the user")
            try:
                # own process group, so a timeout or Ctrl+C also ends whatever the harness started
                p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                     env={**os.environ, **(env or {})}, start_new_session=True)
            except OSError as e:
                return failed("missing", str(e))
            self._running.add(p)
        tell = self.on_step if env else None  # planning and reviewing questions have no task to report on
        where = (env or {}).get("NOCTIS_TASK_ID", "")
        texts: list[list[str]] = [[], []]

        def read(stream, into, live):
            for line in stream:
                into.append(line)
                what = live and self.step(line)
                if what:
                    tell(where, what)

        readers = [threading.Thread(target=read, args=(p.stdout, texts[0], tell and self.streams), daemon=True),
                   threading.Thread(target=read, args=(p.stderr, texts[1], None), daemon=True)]
        for r in readers:
            r.start()
        try:
            seen = _changed(cwd) if tell and not self.streams else {}
            while any(r.is_alive() for r in readers) or p.poll() is None:
                if time.time() - start > self.timeout:
                    _end(p)
                    return failed("timeout", f"timed out after {self.timeout}s")
                for r in readers:
                    r.join(1 if tell and not self.streams else 0.2)
                if p.poll() is None and tell and not self.streams:  # it won't say, so watch its files
                    now = _changed(cwd)
                    for name in [n for n in now if now[n] != seen.get(n)]:
                        tell(where, f"changed {name}")
                    seen = now
            stdout, stderr = "".join(texts[0]), "".join(texts[1])
        finally:
            with self._lock:
                self._running.discard(p)
            for r, stream in zip(readers, (p.stdout, p.stderr)):
                r.join(2)
                if not r.is_alive():
                    stream.close()
        if self._stopped:
            return failed("stopped", "stopped by the user")
        reported = self.error_in(stdout)
        if p.returncode != 0 or reported:
            error = short_error(reported or stderr.strip() or stdout) or f"exit code {p.returncode}"
            return failed(why_failed(error), error)
        out = self.parse(stdout)
        if not out:
            return failed("empty", stderr.strip()[-2000:])
        return RunResult(True, out, "", time.time() - start)

    def stop(self) -> None:
        """End everything this harness is running and refuse new work."""
        with self._lock:
            self._stopped = True
            running = list(self._running)
        for p in running:
            _end(p)


def _changed(cwd: str) -> dict[str, float]:
    """Files in this copy of the project that differ from the last commit, and when they were written."""
    try:
        out = subprocess.run(["git", "ls-files", "-mo", "--exclude-standard"], cwd=cwd, capture_output=True, text=True,
                             errors="replace", stdin=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    found = {}
    for name in out.stdout.splitlines()[:200] if out.returncode == 0 else []:
        try:
            found[name] = os.path.getmtime(os.path.join(cwd, name))
        except OSError:
            pass
    return found


def _events(stdout: str) -> list[dict]:
    """The JSON objects in a harness's output, one per line."""
    found = []
    for line in stdout.splitlines():
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            found.append(data)
    return found


def _end(p: subprocess.Popen) -> None:
    try:
        if hasattr(os, "killpg"):
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
        else:
            p.kill()
    except (ProcessLookupError, PermissionError):
        pass


class ClaudeCode(Harness):
    """Claude Code's non-interactive mode (`claude -p`), on the user's own sign-in."""

    streams = True

    def __init__(self, **kw):
        super().__init__("claude", "claude",
                         ["code", "refactor", "debug", "tests", "review", "planning", "docs"], **kw)
        self.permission_mode = os.environ.get("NOCTIS_CLAUDE_PERMISSION_MODE", "acceptEdits")

    def _base(self, prompt):
        return ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose"] + (["--model", self.model] if self.model else [])

    def command(self, prompt):
        # edits are allowed; of all shell commands, only posting a note and the user's check are
        allowed = [f"Bash({NOTE_COMMAND}:*)"] + ([f"Bash({self.check})"] if self.check else [])
        return self._base(prompt) + ["--permission-mode", self.permission_mode, "--allowedTools", *allowed] + self.extra_args

    def ask_command(self, prompt):
        return self._base(prompt) + ["--tools", ""] + self.extra_args

    @staticmethod
    def _reply(stdout) -> dict:
        return next((d for d in reversed(_events(stdout)) if "is_error" in d or d.get("type") == "result"), {})

    def step(self, line):
        if '"assistant"' not in line:
            return ""
        for d in _events(line):
            parts = (d.get("message") or {}).get("content") if d.get("type") == "assistant" else None
            for c in parts if isinstance(parts, list) else []:
                if c.get("type") == "text" and str(c.get("text") or "").strip():
                    return brief(c["text"])
                if c.get("type") != "tool_use":
                    continue
                name, given = c.get("name"), c.get("input") or {}
                if name == "Bash":
                    return _shell(given.get("command"))
                if name in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
                    return f"{'writing' if name == 'Write' else 'editing'} {_file(given.get('file_path') or given.get('notebook_path'))}"
                if name == "Read":
                    return f"reading {_file(given.get('file_path'))}"
                if name in ("Grep", "Glob"):
                    return f"searching for {brief(given.get('pattern', ''), 60)}"
                return f"using {brief(name, 40)}"
        return ""

    def parse(self, stdout):
        data = self._reply(stdout)
        if not data:
            return stdout.strip()
        return "" if data.get("is_error") else str(data.get("result") or "").strip()

    def error_in(self, stdout):
        data = self._reply(stdout)
        return str(data.get("result") or data.get("subtype") or "unknown error") if data.get("is_error") else ""


class CodexCLI(Harness):
    streams = True

    def __init__(self, **kw):
        super().__init__("codex", "codex", ["code", "scripts", "tests", "debug"], **kw)

    def _base(self, prompt, sandbox):
        return ["codex", "exec", prompt, "--sandbox", sandbox, "--skip-git-repo-check", "--json"] + \
               (["--model", self.model] if self.model else [])

    def command(self, prompt):
        cmd = self._base(prompt, "workspace-write")
        return cmd + (["--add-dir", self.shared_dir] if self.shared_dir else []) + self.extra_args

    def ask_command(self, prompt):
        return self._base(prompt, "read-only") + self.extra_args

    def parse(self, stdout):
        said = [d["item"].get("text") for d in _events(stdout)
                if d.get("type") == "item.completed" and (d.get("item") or {}).get("type") == "agent_message"]
        return str(said[-1] or "").strip() if said else ""

    def error_in(self, stdout):
        for d in reversed(_events(stdout)):
            if d.get("type") == "turn.completed":
                return ""  # an error it got over by itself
            if d.get("type") in ("turn.failed", "error"):
                return str((d.get("error") or {}).get("message") or d.get("message") or "unknown error")
        return ""

    def step(self, line):
        for d in _events(line):
            item, begun = d.get("item") or {}, d.get("type") == "item.started"
            if item.get("type") == "command_execution" and begun:
                return _shell(item.get("command"))
            if item.get("type") == "file_change" and not begun:
                return "editing " + ", ".join(dict.fromkeys(_file(c.get("path")) for c in item.get("changes") or []))
            if item.get("type") == "agent_message" and not begun:
                return brief(item.get("text") or "")
        return ""


class GeminiCLI(Harness):
    def __init__(self, **kw):
        super().__init__("gemini", "gemini", ["research", "docs", "frontend", "large-context", "planning"], **kw)

    def _base(self, prompt, mode):
        return ["gemini", "-p", prompt, "--approval-mode", mode, "--skip-trust"] + \
               (["-m", self.model] if self.model else []) + self.extra_args

    def command(self, prompt):
        return self._base(prompt, "auto_edit")

    def ask_command(self, prompt):
        return self._base(prompt, "plan")


class Aider(Harness):
    def __init__(self, **kw):
        super().__init__("aider", "aider", ["code", "refactor", "git"], **kw)

    def command(self, prompt):
        cmd = ["aider", "--message", prompt, "--yes-always", "--no-pretty"]
        if self.model:
            cmd += ["--model", self.model]
        return cmd + self.extra_args


class OpenCode(Harness):
    def __init__(self, **kw):
        super().__init__("opencode", "opencode", ["code", "frontend", "scripts"], **kw)

    def command(self, prompt):
        cmd = ["opencode", "run", prompt]
        if self.model:
            cmd += ["-m", self.model]
        return cmd + self.extra_args


class FakeHarness(Harness):
    """A stand-in harness (noctis/fake_harness.py) so demos and tests run on any machine."""

    streams = True

    def __init__(self, name: str, skills: list[str], act: str = "review", delay: float = 0.3, **kw):
        super().__init__(name, sys.executable, skills, **kw)
        self.act, self.delay = act, delay

    def command(self, prompt):
        return [sys.executable, "-m", "noctis.fake_harness", "--name", self.name, "--act", self.act,
                "--delay", str(self.delay), "--prompt", prompt]

    def step(self, line):
        return line[6:].strip() if line.startswith("step: ") else ""

    def parse(self, stdout):
        return "\n".join(l for l in stdout.splitlines() if not l.startswith("step: ")).strip()


KNOWN = [ClaudeCode, CodexCLI, GeminiCLI, Aider, OpenCode]


# How to connect each one: what to install and how to sign in. Noctis never sees the sign-in.
CONNECT = {
    "claude": {"label": "Claude Code", "install": "npm install -g @anthropic-ai/claude-code", "signin": "claude",
               "how": "Start it once and sign in with your Claude account.", "docs": "https://code.claude.com/docs"},
    "codex": {"label": "Codex CLI", "install": "npm install -g @openai/codex", "signin": "codex login",
              "how": "Sign in with your ChatGPT account.", "docs": "https://github.com/openai/codex"},
    "gemini": {"label": "Gemini CLI", "install": "npm install -g @google/gemini-cli", "signin": "gemini",
               "how": "Start it once and pick a way to sign in.", "docs": "https://github.com/google-gemini/gemini-cli"},
    "opencode": {"label": "OpenCode", "install": "npm install -g opencode-ai", "signin": "opencode auth login",
                 "how": "Pick a provider and sign in to it.", "docs": "https://opencode.ai/docs"},
    "aider": {"label": "Aider", "install": "uv tool install --python 3.12 aider-chat", "signin": "aider",
              "how": "Aider asks for a model provider's key the first time. Give the key to Aider, not to Noctis.",
              "docs": "https://aider.chat/docs"},
}
# What to do when an agent stopped in the middle of a run, by the reason Noctis noted.
REMEDY = {
    "limit": "It has used up its plan for now. Its tasks go to another agent until the limit resets.",
    "signin": "Its sign-in was refused. Run the sign-in command, then start the run again.",
    "model": "Your account can't use the model it is set to. Pick another with /model NAME=MODEL.",
    "missing": "Its command could not be started. Install it again.",
}


def roster() -> list[dict]:
    """Every agent Noctis can drive, whether it is installed here, and how to connect it."""
    return [{"name": h.name, "skills": h.skills, "installed": h.available(), **CONNECT[h.name]} for h in (cls() for cls in KNOWN)]


def detect(models: dict[str, str] | None = None) -> list[Harness]:
    """Every known harness that is installed on this machine."""
    models = models or {}
    found = []
    for cls in KNOWN:
        h = cls()
        h.model = models.get(h.name)
        if h.available():
            found.append(h)
    return found


def demo_harnesses(delay: float = 0.3) -> list[Harness]:
    """Three stand-ins. One ships a bug on its first try and one is out of quota, so a demo
    shows the check failing, work going back, and a task changing hands."""
    return [
        FakeHarness("fake-coder", ["code", "tests", "debug", "refactor"], act="code", delay=delay),
        FakeHarness("fake-writer", ["docs", "research", "frontend", "planning"], act="docs", delay=delay),
        FakeHarness("fake-checker", ["review", "tests"], act="limit", delay=delay),
    ]
