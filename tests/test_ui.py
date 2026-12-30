import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from unittest import mock

from noctis.cpu import FixedCpu
from noctis.harnesses import demo_harnesses
from noctis.manager import Manager
from noctis.server import serve
from noctis.tui import render_lines
from noctis.view import load, replay, rewind, snapshot
from noctis.whiteboard import Whiteboard

os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"


def _finished_board(tmp):
    path = os.path.join(tmp, "board.json")
    Manager(demo_harnesses(0.05), Whiteboard(path), cpu=FixedCpu(10), cwd=tmp).run("Add a CSV export")
    return path


class Views(unittest.TestCase):
    def test_snapshot_and_terminal_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = snapshot(load(_finished_board(tmp)))
            names = [d["name"] for d in snap["desks"]]
            self.assertEqual(names, ["fake-coder", "fake-writer", "fake-checker"])
            self.assertEqual([d["state"] for d in snap["desks"]], ["done", "done", "out"])
            text = "\n".join(l for l, _ in render_lines(snap, 120))
            self.assertIn("fake-coder", text)
            self.assertIn("WHITEBOARD", text)
            self.assertIn("handoff", text)

    def test_replay_ends_where_the_run_ended(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = load(_finished_board(tmp))
        last = rewind(board, len(board["entries"]))
        self.assertEqual([(t["id"], t["status"], t["assignee"]) for t in last["tasks"]],
                         [(t["id"], t["status"], t["assignee"]) for t in board["tasks"]])
        r = replay(board)
        self.assertEqual(len(r["frames"]), len(board["entries"]))
        self.assertEqual(r["frames"][0]["tasks"], [])          # only the goal is up
        self.assertEqual({t["status"] for t in r["frames"][1]["tasks"]}, {"open"})
        # a hand-over is the old agent's trouble, not the new one's
        at = next(i for i, e in enumerate(r["entries"]) if e["kind"] == "handoff")
        desks = {d["name"]: d["state"] for d in r["frames"][at]["desks"]}
        self.assertEqual((desks["fake-checker"], desks["fake-coder"]), ("out", "idle"))

    def test_hosted_demo_runs_the_real_manager(self):
        from api.demo import run_demo
        with mock.patch("noctis.workspace.shutil.which", return_value=None):  # servers may not have git
            r = run_demo()
        self.assertTrue(r["entries"][-1]["data"]["ok"])
        self.assertTrue(r["frames"][-1]["demo"])
        self.assertIn("sent_back", [e["kind"] for e in r["entries"]])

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
                self.assertEqual(len(state["desks"]), 3)
                page = urllib.request.urlopen(base + "/").read().decode()
                self.assertIn("panel.js", page)
                self.assertEqual(urllib.request.urlopen(base + "/office.js").status, 200)
                with self.assertRaises(urllib.error.HTTPError):
                    urllib.request.urlopen(base + "/../cli.py")
                req = urllib.request.Request(base + "/api/message", data=json.dumps({"to": "fake-coder", "text": "hi"}).encode(),
                                             headers={"Content-Type": "application/json"}, method="POST")
                self.assertEqual(urllib.request.urlopen(req).status, 200)
                self.assertTrue(os.path.exists(path + ".notes.jsonl"))
                for headers in ({"Content-Type": "text/plain"}, {"Content-Type": "application/json", "Host": "evil.example"}):
                    with self.assertRaises(urllib.error.HTTPError) as no:  # requests other sites could make
                        urllib.request.urlopen(urllib.request.Request(base + "/api/message", data=b"{}", headers=headers))
                    no.exception.close()
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
