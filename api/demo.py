"""Hosted demo endpoint (Vercel): one fresh run of the real manager with scripted stand-ins.

It takes no input, starts no AI model and works in a throwaway folder, so a
public URL can't be used to run anything else or to spend anyone's plan.
"""

import json
import os
import shutil
import sys
import tempfile
from http.server import BaseHTTPRequestHandler

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from noctis.cli import DEMO_CHECK, demo_project
from noctis.cpu import FixedCpu
from noctis.harnesses import demo_harnesses
from noctis.manager import Manager
from noctis.view import replay
from noctis.whiteboard import Whiteboard
from noctis.workspace import open_workspace


def run_demo() -> dict:
    project, notes = demo_project(), tempfile.mkdtemp(prefix="noctis-board-")
    try:
        board = Whiteboard(os.path.join(notes, "board.json"))
        board.demo = True
        work = open_workspace(project, "demo")
        # Without git the stand-ins share one folder, so they take turns.
        # The CPU reading of a shared server says nothing about this run
        Manager(demo_harnesses(0.2), board, cpu=FixedCpu(0), check=DEMO_CHECK,
                max_parallel=2 if work.branch else 1, workspace=work).run("Add a CSV export to the members page")
        return replay(board.to_dict())
    finally:
        shutil.rmtree(project, ignore_errors=True)
        shutil.rmtree(notes, ignore_errors=True)


class handler(BaseHTTPRequestHandler):
    def do_GET(self):  # someone opened the address itself
        self._send(405, {"error": "use the Run a demo now button on the front page"})

    def do_POST(self):
        try:
            code, body = 200, run_demo()
        except Exception as e:  # the page shows a plain message; the reason goes to the server log
            print(f"demo failed: {type(e).__name__}: {e}", file=sys.stderr)
            code, body = 500, {"error": "the demo run failed"}
        self._send(code, body)

    def _send(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
