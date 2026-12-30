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
        try:
            stdout, stderr = p.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            _end(p)
            p.communicate()
            return failed("timeout", f"timed out after {self.timeout}s")
        finally:
            with self._lock:
                self._running.discard(p)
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

    def __init__(self, **kw):
        super().__init__("claude", "claude",
                         ["code", "refactor", "debug", "tests", "review", "planning", "docs"], **kw)
        self.permission_mode = os.environ.get("NOCTIS_CLAUDE_PERMISSION_MODE", "acceptEdits")

    def _base(self, prompt):
        return ["claude", "-p", prompt, "--output-format", "json"] + (["--model", self.model] if self.model else [])

    def command(self, prompt):
        # edits are allowed; of all shell commands, only posting a note and the user's check are
        allowed = [f"Bash({NOTE_COMMAND}:*)"] + ([f"Bash({self.check})"] if self.check else [])
        return self._base(prompt) + ["--permission-mode", self.permission_mode, "--allowedTools", *allowed] + self.extra_args

    def ask_command(self, prompt):
        return self._base(prompt) + ["--tools", ""] + self.extra_args

    @staticmethod
    def _reply(stdout) -> dict:
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            return {}
        return data if isinstance(data, dict) else {}

    def parse(self, stdout):
        data = self._reply(stdout)
        if not data:
            return stdout.strip()
        return "" if data.get("is_error") else str(data.get("result") or "").strip()

    def error_in(self, stdout):
        data = self._reply(stdout)
        return str(data.get("result") or data.get("subtype") or "unknown error") if data.get("is_error") else ""


class CodexCLI(Harness):
    def __init__(self, **kw):
        super().__init__("codex", "codex", ["code", "scripts", "tests", "debug"], **kw)

    def _base(self, prompt, sandbox):
        return ["codex", "exec", prompt, "--sandbox", sandbox, "--skip-git-repo-check", "--color", "never"] + \
               (["--model", self.model] if self.model else [])

    def command(self, prompt):
        cmd = self._base(prompt, "workspace-write")
        return cmd + (["--add-dir", self.shared_dir] if self.shared_dir else []) + self.extra_args

    def ask_command(self, prompt):
        return self._base(prompt, "read-only") + self.extra_args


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

    def __init__(self, name: str, skills: list[str], act: str = "review", delay: float = 0.3, **kw):
        super().__init__(name, sys.executable, skills, **kw)
        self.act, self.delay = act, delay

    def command(self, prompt):
        return [sys.executable, "-m", "noctis.fake_harness", "--name", self.name, "--act", self.act,
                "--delay", str(self.delay), "--prompt", prompt]


KNOWN = [ClaudeCode, CodexCLI, GeminiCLI, Aider, OpenCode]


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
