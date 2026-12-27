import json
import os
import tempfile
import threading
import unittest
import urllib.request

from noctis.cpu import FixedCpu
from noctis.harnesses import demo_harnesses
from noctis.manager import Manager
from noctis.server import serve
from noctis.tui import render_lines
from noctis.view import load, snapshot
from noctis.whiteboard import Whiteboard

os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"


def _finished_board(tmp):
    path = os.path.join(tmp, "board.json")
    Manager(demo_harnesses(), Whiteboard(path), cpu=FixedCpu(10), cwd=tmp).run("Add a CSV export")
    return path


class Views(unittest.TestCase):
    def test_snapshot_and_terminal_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = snapshot(load(_finished_board(tmp)))
            names = [d["name"] for d in snap["desks"]]
            self.assertEqual(names, ["fake-coder", "fake-writer"])
            self.assertTrue(all(d["state"] == "done" for d in snap["desks"]))
            text = "\n".join(l for l, _ in render_lines(snap, 120))
            self.assertIn("fake-coder", text)
            self.assertIn("WHITEBOARD", text)
            self.assertIn("sent_back", text)

    def test_snapshot_mid_run(self):
        board = {"goal": "g", "harnesses": [{"name": "a"}, {"name": "b"}], "cpu": 50,
                 "tasks": [{"id": "t1", "title": "x", "assignee": "a", "status": "claimed"}],
                 "entries": [{"seq": 1, "at": 0, "actor": "a", "kind": "claim", "task_id": "t1", "text": "x", "data": {}}]}
        desks = {d["name"]: d for d in snapshot(board)["desks"]}
        self.assertEqual(desks["a"]["state"], "working")
        self.assertEqual(desks["b"]["state"], "idle")

    def test_app_serves_state_page_and_takes_messages(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = _finished_board(tmp)
            srv = serve(path, port=0, live_cpu=False)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_port}"
            try:
                state = json.load(urllib.request.urlopen(base + "/api/state"))
                self.assertEqual(len(state["desks"]), 2)
                page = urllib.request.urlopen(base + "/").read().decode()
                self.assertIn("office.js", page)
                self.assertEqual(urllib.request.urlopen(base + "/office.js").status, 200)
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(base + "/../cli.py")
                req = urllib.request.Request(base + "/api/message", data=json.dumps({"to": "fake-coder", "text": "hi"}).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                self.assertEqual(urllib.request.urlopen(req).status, 200)
                self.assertTrue(os.path.exists(path + ".notes.jsonl"))
            finally:
                srv.shutdown()


if __name__ == "__main__":
    unittest.main()
