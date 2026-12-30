"""`noctis app`: the window you can start work from.

A goal given in the window goes through the same `noctis run` as everywhere else, in a process of
its own; the page shows its whiteboard. Only this machine can reach it.
"""

from __future__ import annotations

import json
import os
import plistlib
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

from .harnesses import detect
from .server import WEB, serve
from .view import load
from .workspace import merge_result

HOME = os.path.join(os.path.expanduser("~"), ".noctis")


def new_board() -> str:
    """Where a run keeps its whiteboard: not in the project, to leave it clean."""
    return os.path.join(HOME, "runs", f"board-{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}.json")


class Problem(ValueError):
    """Something the user can put right; the text is shown to them."""


class Hub:
    """The run this window shows, and the one process it may have going."""

    def __init__(self, folder: str = ""):
        self.board = ""
        self.folder = os.path.abspath(folder) if folder else self._remembered().get("folder", "")
        self.proc: subprocess.Popen | None = None
        self.approved = False
        self.seen = time.time()  # when a page last asked for news
        self.lock = threading.Lock()

    # --- what the page is told ------------------------------------------------
    def running(self) -> bool:
        return bool(self.proc and self.proc.poll() is None)

    def status(self, board: dict) -> dict:
        self.seen = time.time()
        kinds = {e["kind"] for e in board["entries"]}
        final = next((e for e in reversed(board["entries"]) if e["kind"] == "final"), None)
        out = {"running": self.running(), "waiting": self.running() and "plan" in kinds and not self.approved,
               "folder": self.folder, "branch": (final or {}).get("data", {}).get("branch"), "problem": ""}
        if self.proc and not self.running() and self.proc.returncode == 2:
            out["problem"] = self.log().removeprefix("error: ") or "The run could not start."
        return out

    def log(self) -> str:
        try:
            with open(self.board + ".log", encoding="utf-8", errors="replace") as f:
                return f.read()[-600:].strip()
        except OSError:
            return ""

    def project(self, folder: str) -> dict:
        from .session import suggest_check
        folder = os.path.abspath(os.path.expanduser(folder)) if folder else ""
        ok = os.path.isdir(folder)
        git = ok and subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=folder, capture_output=True).returncode == 0
        return {"folder": folder, "exists": ok, "git": git,
                "check": self._remembered().get("checks", {}).get(folder) or (suggest_check(folder) if ok else "")}

    def recent(self) -> list[dict]:
        folder, out = os.path.join(HOME, "runs"), []
        names = sorted((n for n in os.listdir(folder) if n.endswith(".json")), reverse=True) if os.path.isdir(folder) else []
        for n in names[:12]:
            try:
                b = load(os.path.join(folder, n))
                out.append({"id": n, "goal": b["goal"], "at": b["entries"][0]["at"], "demo": b.get("demo", False),
                            "done": sum(t["status"] == "done" for t in b["tasks"]), "tasks": len(b["tasks"])})
            except (OSError, ValueError, KeyError, IndexError):
                continue
        return out

    def past(self, name: str) -> str:
        """The file of an earlier run; only ones Noctis made."""
        path = os.path.join(HOME, "runs", os.path.basename(name))
        return path if name.endswith(".json") and os.path.isfile(path) else ""

    # --- what the page can ask for --------------------------------------------
    def start(self, goal: str, folder: str = "", agents: list[str] = (), check: str = "", brain: str = "rules", demo: bool = False) -> None:
        with self.lock:
            if self.running():
                raise Problem("A run is already going. Stop it first.")
            if not goal.strip():
                raise Problem("Write what you want done.")
            args = ["--demo"]
            if not demo:
                there = self.project(folder)
                if not there["exists"]:
                    raise Problem("Choose the folder of your project.")
                found = [h.name for h in detect()]
                use = [a for a in agents if a in found]
                if not use:
                    raise Problem("Choose at least one agent that is installed.")
                self.folder = there["folder"]
                args = ["--cwd", self.folder, "--brain", brain if brain in use else "rules"]
                for a in use:
                    args += ["--harness", a]
                if check.strip():
                    args += ["--check", check.strip()]
                self._remember(self.folder, check.strip())
            self.board, self.approved = new_board(), False
            os.makedirs(os.path.dirname(self.board), exist_ok=True)
            env = {**os.environ, "NOCTIS_APP": "1", "PYTHONPATH": os.pathsep.join(filter(None, [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.environ.get("PYTHONPATH")]))}
            with open(self.board + ".log", "wb") as log:
                self.proc = subprocess.Popen([sys.executable, "-m", "noctis", "run", "--plain", *args, "--board", self.board, "--", goal.strip()],
                                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, env=env,
                                             creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))

    def approve(self, yes: bool, moves: dict | None = None, note: str = "") -> None:
        """Answers the questions `noctis run` asks after planning."""
        with self.lock:
            if not self.running() or self.approved:
                raise Problem("No plan is waiting for an answer.")
            word = lambda s: "".join(c for c in str(s) if c.isalnum() or c in "-_")
            line = " ".join(f"{word(t)}={word(n)}" for t, n in (moves or {}).items())
            self.approved = True
            try:
                self.proc.stdin.write(f"{line}\n{' '.join(note.split())}\n{'y' if yes else 'n'}\n".encode())
                self.proc.stdin.close()
            except OSError:
                raise Problem("The run has ended.") from None

    def stop(self) -> None:
        if self.running():
            self.proc.send_signal(getattr(signal, "CTRL_BREAK_EVENT", signal.SIGINT))

    def _result(self) -> str:
        branch = self.status(load(self.board))["branch"]
        if not branch or load(self.board).get("demo"):
            raise Problem("This run left no result to take over.")
        return branch

    def diff(self) -> str:
        p = subprocess.run(["git", "diff", f"HEAD...{self._result()}", "--"], cwd=self.folder, capture_output=True, text=True, errors="replace")
        return (p.stdout or p.stderr)[:200_000]

    def merge(self) -> str:
        ok, text = merge_result(self.folder, self._result())
        if not ok:
            raise Problem(text)
        return text

    def pick_folder(self) -> str:
        """The computer's own folder window, where there is one."""
        if sys.platform == "darwin":
            cmd = ["osascript", "-e", 'POSIX path of (choose folder with prompt "Which project should the agents work in?")']
        elif shutil.which("zenity"):
            cmd = ["zenity", "--file-selection", "--directory"]
        else:
            raise Problem("Type the folder's path here.")
        p = subprocess.run(cmd, capture_output=True, text=True)
        path = p.stdout.strip()
        return path.rstrip("/") or path

    # --- remembered between starts ---------------------------------------------
    def _remembered(self) -> dict:
        try:
            with open(os.path.join(HOME, "app.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _remember(self, folder: str, check: str) -> None:
        kept = self._remembered()
        kept["folder"] = folder
        kept.setdefault("checks", {})[folder] = check
        os.makedirs(HOME, exist_ok=True)
        with open(os.path.join(HOME, "app.json"), "w", encoding="utf-8") as f:
            json.dump(kept, f)


# --- the window ----------------------------------------------------------------
def show(url: str) -> None:
    """A window without browser bars where Chrome or a relative is installed, else a browser tab."""
    if sys.platform == "darwin":
        for name in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            if os.path.isdir(f"/Applications/{name}.app"):
                subprocess.Popen(["open", "-na", name, "--args", f"--app={url}", "--window-size=1440,900"])
                return
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "brave-browser", "msedge", "chrome"):
        if shutil.which(name):
            subprocess.Popen([name, f"--app={url}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
    webbrowser.open(url)


def open_app(folder: str = "", port: int = 8765, window: bool = True, idle: bool = False) -> int:
    hub = Hub(folder)
    try:
        srv = serve("", port=port, hub=hub)
    except OSError:
        url = f"http://127.0.0.1:{port}/"
        try:  # Noctis is open already: show that one
            with urllib.request.urlopen(url + "api/state", timeout=2) as r:
                if json.load(r).get("app"):
                    show(url)
                    return 0
        except (OSError, ValueError):
            pass
        srv = serve("", port=0, hub=hub)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Noctis: {url}  (Ctrl+C to close)", flush=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if window:
        show(url)
    try:
        while not idle or hub.running() or time.time() - hub.seen < 150:  # hidden pages report once a minute
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    if hub.running():
        hub.stop()
        hub.proc.wait(15)
    return 0


def install(folder: str = "") -> str:
    """Puts Noctis among the computer's apps. Returns where."""
    command = os.path.abspath(shutil.which("noctis") or sys.argv[0])
    if sys.platform == "darwin":
        app = os.path.join(folder or os.path.join(os.path.expanduser("~"), "Applications"), "Noctis.app", "Contents")
        for d in ("MacOS", "Resources"):
            os.makedirs(os.path.join(app, d), exist_ok=True)
        with open(os.path.join(app, "Info.plist"), "wb") as f:
            plistlib.dump({"CFBundleName": "Noctis", "CFBundleIdentifier": "dev.noctis.app", "CFBundleExecutable": "noctis", "CFBundlePackageType": "APPL",
                           "CFBundleIconFile": "noctis", "CFBundleShortVersionString": "0.2.0", "LSUIElement": True, "LSArchitecturePriority": ["arm64", "x86_64"]}, f)
        shutil.copy(os.path.join(WEB, "noctis.icns"), os.path.join(app, "Resources"))
        start = os.path.join(app, "MacOS", "noctis")
        with open(start, "w", encoding="utf-8") as f:  # a login shell, so the agents' commands are found
            f.write(f'#!/bin/sh\nexec "${{SHELL:-/bin/zsh}}" -lic \'exec "{command}" app --idle\'\n')
        os.chmod(start, 0o755)
        return os.path.dirname(app)
    if sys.platform.startswith("linux"):
        path = os.path.join(folder or os.path.join(os.path.expanduser("~"), ".local", "share", "applications"), "noctis.desktop")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"[Desktop Entry]\nType=Application\nName=Noctis\nComment=Your coding agents as one team\nExec=\"{command}\" app --idle\n"
                    f"Icon={os.path.join(WEB, 'icon.png')}\nCategories=Development;\n")
        return path
    return ""
