"""Adapters for the coding harnesses Noctis drives.

Noctis has no model of its own. It runs harnesses that are already installed
(Claude Code, Codex CLI, Gemini CLI, Aider, OpenCode), each through its own
command-line app, signed in the way the user signed it in. Each adapter knows
how to find the harness, what it is good at, and how to hand it one task
without a person at the keyboard.

Only the Claude Code command below has been checked against its docs
(Dec 27, 2026). Check the others on your machine with `--help` before a demo.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field


@dataclass
class Harness:
    name: str
    binary: str
    skills: list[str]
    model: str | None = None  # optional: give this harness a different model
    timeout: int = 900
    extra_args: list[str] = field(default_factory=list)

    def command(self, prompt: str) -> list[str]:  # pragma: no cover - per adapter
        raise NotImplementedError

    def parse(self, stdout: str) -> str:
        return stdout.strip()

    def available(self) -> bool:
        return shutil.which(self.binary) is not None

    def run(self, prompt: str, cwd: str, env: dict | None = None) -> "RunResult":
        start = time.time()
        try:
            p = subprocess.run(self.command(prompt), cwd=cwd, capture_output=True, text=True,
                               timeout=self.timeout, env={**os.environ, **(env or {})})
        except subprocess.TimeoutExpired:
            return RunResult(False, "", f"timed out after {self.timeout}s", time.time() - start)
        except OSError as e:
            return RunResult(False, "", str(e), time.time() - start)
        out = self.parse(p.stdout)
        ok = p.returncode == 0 and bool(out)
        return RunResult(ok, out, p.stderr.strip()[-2000:], time.time() - start)


@dataclass
class RunResult:
    ok: bool
    output: str
    error: str
    seconds: float


class ClaudeCode(Harness):
    """Claude Code's non-interactive mode (`claude -p`), on the user's own sign-in."""

    def __init__(self, **kw):
        super().__init__("claude", "claude",
                         ["code", "refactor", "debug", "tests", "review", "planning", "docs"], **kw)
        self.permission_mode = os.environ.get("NOCTIS_CLAUDE_PERMISSION_MODE", "acceptEdits")

    def command(self, prompt):
        cmd = ["claude", "-p", prompt, "--output-format", "json", "--permission-mode", self.permission_mode]
        if self.model:
            cmd += ["--model", self.model]
        return cmd + self.extra_args

    def parse(self, stdout):
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            return stdout.strip()
        if data.get("is_error"):
            return ""
        return str(data.get("result", "")).strip()


class CodexCLI(Harness):
    def __init__(self, **kw):
        super().__init__("codex", "codex", ["code", "scripts", "tests", "debug"], **kw)

    def command(self, prompt):
        cmd = ["codex", "exec", prompt]
        if self.model:
            cmd += ["--model", self.model]
        return cmd + self.extra_args


class GeminiCLI(Harness):
    def __init__(self, **kw):
        super().__init__("gemini", "gemini", ["research", "docs", "frontend", "large-context", "planning"], **kw)

    def command(self, prompt):
        cmd = ["gemini", "-p", prompt]
        if self.model:
            cmd += ["-m", self.model]
        return cmd + self.extra_args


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

    def __init__(self, name: str, skills: list[str], delay: float = 0.3, fail_first: bool = False, **kw):
        super().__init__(name, sys.executable, skills, **kw)
        self.delay, self.fail_first = delay, fail_first

    def command(self, prompt):
        cmd = [sys.executable, "-m", "noctis.fake_harness", "--name", self.name,
               "--delay", str(self.delay), "--prompt", prompt]
        return cmd + (["--fail-first"] if self.fail_first else [])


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


def demo_harnesses() -> list[Harness]:
    return [
        FakeHarness("fake-coder", ["code", "tests", "debug", "refactor"]),
        FakeHarness("fake-writer", ["docs", "research", "frontend", "planning"], fail_first=True),
    ]
