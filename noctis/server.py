"""The Noctis app: `python -m noctis serve --board FILE` then open http://127.0.0.1:8765

Serves the 3D office page and a small JSON API that reads the whiteboard. Only
listens on this machine unless you pass --host.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .cpu import CpuMonitor
from .view import load, snapshot
from .whiteboard import Whiteboard

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css"}


class _Cpu:
    """Samples CPU in the background so API calls never wait on it."""

    def __init__(self):
        self.value = None
        self._mon = CpuMonitor()
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            self.value = round(self._mon.percent(1.0), 1)


def make_handler(board_path: str, cpu: _Cpu | None):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/api/state":
                snap = snapshot(load(board_path))
                if cpu and cpu.value is not None:
                    snap["cpu"] = cpu.value
                return self._send(200, json.dumps(snap).encode())
            name = "index.html" if path in ("/", "") else path.lstrip("/")
            full = os.path.normpath(os.path.join(WEB, name))
            if not full.startswith(WEB + os.sep) or not os.path.isfile(full):
                return self._send(404, b'{"error": "not found"}')
            with open(full, "rb") as f:
                self._send(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))

        def do_POST(self):
            if self.path != "/api/message":
                return self._send(404, b'{"error": "not found"}')
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(min(n, 10000)) or b"{}")
                text = str(body.get("text", "")).strip()[:1000]
                to = str(body.get("to", "")).strip()[:60] or None
            except (ValueError, json.JSONDecodeError):
                return self._send(400, b'{"error": "bad request"}')
            if not text:
                return self._send(400, b'{"error": "empty"}')
            Whiteboard.append_note(board_path, "user", f"to {to}: {text}" if to else text, None)
            self._send(200, b'{"ok": true}')

        def log_message(self, *a):
            pass

    return Handler


def serve(board_path: str, host: str = "127.0.0.1", port: int = 8765, live_cpu: bool = True) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(board_path, _Cpu() if live_cpu else None))
    return srv
