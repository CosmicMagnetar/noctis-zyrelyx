"""The Noctis app: `python -m noctis serve --board FILE` then open http://127.0.0.1:8765

Serves the 3D office page and a small JSON API that reads the whiteboard. Only
listens on this machine unless you pass --host.
"""

from __future__ import annotations

import json
import os
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .cpu import CpuMonitor
from .harnesses import REMEDY, roster
from .view import load, replay, snapshot
from .whiteboard import Whiteboard

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css",
         ".svg": "image/svg+xml", ".glb": "model/gltf-binary", ".jpg": "image/jpeg", ".webp": "image/webp"}


class _Cpu:
    """Samples CPU in the background so API calls never wait on it."""

    def __init__(self):
        self.value = None
        self._mon = CpuMonitor()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            self.value = round(self._mon.percent(1.0), 1)


LOCAL = ("127.0.0.1", "localhost", "[::1]")


def make_handler(board_path: str, cpu: _Cpu | None, any_host: bool = False, hub=None):
    """`hub` (see app.py) lets the page start, stop and take over runs; without one it only shows `board_path`."""
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, body, code: int = 200):
            self._send(code, json.dumps(body).encode())

        def _ours(self) -> bool:
            """Refuse pages on other sites that point a made-up domain at this machine."""
            if any_host or (self.headers.get("Host") or "").rsplit(":", 1)[0] in LOCAL:
                return True
            self._send(403, b'{"error": "wrong host"}')
            return False

        def do_GET(self):
            if not self._ours():
                return
            path, _, query = self.path.partition("?")
            query = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
            shown = hub.board if hub else board_path
            if path == "/api/state":
                board = load(shown)
                snap = snapshot(board)
                if hub:
                    snap["app"] = hub.status(board)
                if cpu and cpu.value is not None:
                    snap["cpu"] = cpu.value
                return self._json(snap)
            if path == "/api/agents":
                return self._json({"agents": roster(), "remedy": REMEDY})
            if path == "/api/replay":
                past = hub.past(query["run"]) if hub and "run" in query else shown
                return self._json(replay(load(past)))
            if hub and path == "/api/project":
                return self._json(hub.project(query.get("folder", hub.folder)))
            if hub and path == "/api/runs":
                return self._json(hub.recent())
            if hub and path == "/api/diff":
                return self._try(lambda: {"diff": hub.diff()})
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.normpath(os.path.join(WEB, name))
            if not full.startswith(WEB + os.sep) or not os.path.isfile(full):
                return self._send(404, b'{"error": "not found"}')
            with open(full, "rb") as f:
                self._send(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

        def do_POST(self):
            if not self._ours():
                return
            if self.headers.get_content_type() != "application/json":  # a plain form on another site can't send this
                return self._send(415, b'{"error": "send JSON"}')
            action = {"/api/run": self._run, "/api/approve": self._approve, "/api/stop": lambda _: hub.stop(),
                      "/api/merge": lambda _: {"text": hub.merge()}, "/api/folder": lambda _: {"folder": hub.pick_folder()}}.get(self.path) if hub else None
            if not action and self.path != "/api/message":
                return self._send(404, b'{"error": "not found"}')
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 20000)) or b"{}")
                if action:
                    return self._try(lambda: action(body) or {"ok": True})
                text = str(body.get("text", "")).strip()[:1000]
                to = str(body.get("to", "")).strip()[:60] or None
            except (ValueError, AttributeError):
                return self._send(400, b'{"error": "bad request"}')
            if not text:
                return self._send(400, b'{"error": "empty"}')
            Whiteboard.append_note(hub.board if hub else board_path, "user", text, to=to)
            self._send(200, b'{"ok": true}')

        def _try(self, do):
            """Answer with what `do` returns, or with the reason it can't."""
            from .app import Problem
            try:
                self._json(do())
            except Problem as e:
                self._json({"error": str(e)}, 409)

        def _run(self, b):
            hub.start(str(b.get("goal", ""))[:4000], str(b.get("folder", "")), [str(a) for a in b.get("agents") or []],
                      str(b.get("check", ""))[:500], str(b.get("brain", "rules")), b.get("demo") is True)

        def _approve(self, b):
            hub.approve(b.get("yes") is True, b.get("moves") if isinstance(b.get("moves"), dict) else {}, str(b.get("note", ""))[:1000])

        def log_message(self, *a):
            pass

    return Handler


_open: dict[str, ThreadingHTTPServer] = {}


def open_office(board_path: str, replay: bool = False) -> str:
    """Show a run in the browser, on a free port for as long as this program runs. Returns the address."""
    if board_path not in _open:
        _open[board_path] = serve(board_path, port=0)
        threading.Thread(target=_open[board_path].serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{_open[board_path].server_address[1]}/{'?replay' if replay else ''}"
    webbrowser.open(url)
    return url


def serve(board_path: str, host: str = "127.0.0.1", port: int = 8765, live_cpu: bool = True, hub=None) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(
        board_path, _Cpu() if live_cpu else None, any_host=host not in ("127.0.0.1", "localhost", "::1"), hub=hub))
    return srv
