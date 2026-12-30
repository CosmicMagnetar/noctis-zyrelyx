import contextlib
import io
import json
import os
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

from noctis.cpu import FixedCpu
from noctis.harnesses import demo_harnesses
from noctis.manager import Manager
from noctis.server import serve
from noctis import term
from noctis.session import Session
from noctis.tui import LiveRun, event_lines, panel_lines, plan_lines, result_lines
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
            final = next(e for e in snap["entries"] if e["kind"] == "final")
            lines = [*plan_lines(snap["tasks"], 100), *panel_lines(snap, 100, 0, None), *result_lines(snap, final, 100)]
            for e in snap["entries"]:
                lines += event_lines(e, 100, {})
            text = "\n".join(term.plain(l) for l in lines)
            for part in ("Plan", "after t1, t2", "3 of 3 tasks accepted", "handed over", "can't continue"):
                self.assertIn(part, text)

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


class Terminal(unittest.TestCase):
    def test_an_agents_text_cannot_drive_the_terminal(self):
        text = "a\x1b[2Jb\x1b]0;title\x07c\x9b31m\u202e\r\nd"
        for kind in ("note", "error", "sent_back", "handoff"):
            for l in event_lines({"actor": "x\x1b[H", "kind": kind, "task_id": "t1", "text": text, "data": {}}, 80, {}):
                self.assertNotRegex(term.plain(l), r"[\x00-\x1f\x7f-\x9f\u202e]")

    def test_lines_are_cut_to_the_window_also_with_wide_letters(self):
        for text in ("x" * 50, "\u65e5\u672c\u8a9e" * 20):
            self.assertLessEqual(term.width_of(term.paint([(text, "bold")], 21, color=False)), 21)

    def test_frames_are_straight_at_any_width(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = snapshot(load(_finished_board(tmp)))
        final = next(e for e in snap["entries"] if e["kind"] == "final")
        snap["tasks"][0]["title"] = "\u65e5\u672c\u8a9e " * 30
        for width in (30, 52, 80, 200):
            for lines in (plan_lines(snap["tasks"], width), panel_lines(snap, width, 0, 0), result_lines(snap, final, width, 5)):
                framed = [term.width_of(term.plain(l)) for l in lines if l]
                self.assertEqual(len(set(framed)), 1, (width, framed))
                self.assertLess(framed[0], width)

    def test_demo_is_always_labelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            snap = snapshot(load(_finished_board(tmp)))
        snap["demo"], snap["cpu"], snap["throttled"] = True, 90, True
        self.assertIn("scripted stand-ins, not AI", "\n".join(term.plain(l) for l in panel_lines(snap, 80, 5, 0)))

    def test_field_edits(self):
        f = term.Field()
        self.assertEqual(f.feed("helo\x7flo there\x17you\r next"), ["hello you"])
        self.assertEqual(f.text, " next")

    def test_live_block_is_replaced_and_printed_lines_stay(self):
        out = io.StringIO()
        s = term.Screen(out)
        s.update(live=[[("one", "")], [("two", "")]])
        out.truncate(0)
        s.update([[("kept", "")]], live=[[("three", "")]])
        self.assertIn("\x1b[2A\x1b[J", out.getvalue())
        self.assertLess(out.getvalue().index("kept"), out.getvalue().index("three"))

    def _live(self, answer):
        """A demo run with the plan answered from the keyboard."""
        with tempfile.TemporaryDirectory() as tmp:
            board = Whiteboard(os.path.join(tmp, "board.json"))
            mgr = Manager(demo_harnesses(0.05), board, cpu=FixedCpu(10), cwd=tmp)
            typed = list(answer)

            class FakeKeys:
                def __enter__(self): return self
                def __exit__(self, *a): pass
                def read(self, wait):
                    time.sleep(0.02)
                    return typed.pop(0) if typed and live._waiting else ""

            live = LiveRun(term.Screen(io.StringIO()))
            with mock.patch("noctis.tui.Keys", FakeKeys):
                return live.run(mgr, "x"), mgr, board

    def test_plan_can_be_changed_and_approved(self):
        final, mgr, board = self._live(["use tabs\r", "t2=fake-coder\r", "\r"])
        self.assertIn("3 of 3", final)
        self.assertEqual((mgr.extra, board.tasks["t2"].assignee), ("use tabs", "fake-coder"))

    def test_saying_no_runs_nothing(self):
        final, _, board = self._live(["n\r"])
        self.assertIsNone(final)
        self.assertFalse(any(e.kind == "claim" for e in board.entries))

    def test_session_merge_backs_out_of_a_clash(self):
        with tempfile.TemporaryDirectory() as tmp:
            def git(*a):
                return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *a], cwd=tmp,
                                      check=True, capture_output=True, text=True).stdout
            def write(text):
                with open(os.path.join(tmp, "a.txt"), "w") as f:
                    f.write(text)
                git("add", "-A"), git("commit", "-qm", text)
            git("init", "-q", "-b", "main"), git("config", "user.name", "t"), git("config", "user.email", "t@localhost")
            write("start"), git("checkout", "-qb", "work"), write("theirs"), git("checkout", "-q", "main"), write("mine")
            s = Session(None, tmp)
            s.last = {"branch": "work", "cwd": tmp, "demo": False, "board": ""}
            with contextlib.redirect_stdout(io.StringIO()) as out:
                s.handle("/merge")
            self.assertIn("nothing was merged", out.getvalue())
            self.assertEqual(git("status", "--porcelain"), "")


if __name__ == "__main__":
    unittest.main()
