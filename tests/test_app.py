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

from noctis import app, term
from noctis.browse import Browser
from noctis.harnesses import CONNECT, KNOWN, ClaudeCode, CodexCLI, roster
from noctis.server import serve
from noctis.view import snapshot


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], cwd=cwd,
                          check=True, capture_output=True, text=True).stdout


class App(unittest.TestCase):
    """The app from the page's side: every request goes through the real server."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patch = mock.patch.object(app, "HOME", self.tmp.name)
        patch.start()
        self.addCleanup(patch.stop)
        self.hub = app.Hub()
        self.srv = serve("", port=0, live_cpu=False, hub=self.hub)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.addCleanup(self._end)

    def _end(self):
        if self.hub.running():
            self.hub.proc.kill()
        if self.hub.proc:
            self.hub.proc.wait()
            self.hub.proc.stdin.close()

    def ask(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/{path}",
                                     data=None if body is None else json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.load(e)

    def until(self, test, seconds=40):
        end = time.time() + seconds
        while time.time() < end:
            state = self.ask("state")[1]
            if test(state):
                return state
            time.sleep(0.05)
        self.fail(f"still waiting; the run said: {self.hub.log()}")

    def test_a_run_from_the_goal_to_the_list_of_earlier_runs(self):
        self.assertEqual(self.ask("run", {"goal": " ", "demo": True})[0], 409)
        self.assertEqual(self.ask("run", {"goal": "Add an export", "demo": True})[0], 200)
        state = self.until(lambda s: s["app"]["waiting"])
        self.assertFalse([e for e in state["entries"] if e["kind"] == "claim"])  # nothing starts before the yes
        self.assertEqual(self.ask("run", {"goal": "Another", "demo": True})[0], 409)
        self.assertEqual(self.ask("approve", {"yes": True, "moves": {"t2": "fake-coder"}})[0], 200)
        self.assertEqual(self.ask("approve", {"yes": True})[0], 409)
        state = self.until(lambda s: not s["app"]["running"])
        self.assertEqual({t["status"] for t in state["tasks"]}, {"done"})
        self.assertEqual(state["tasks"][1]["assignee"], "fake-coder")
        self.assertIn("step", {e["kind"] for e in state["entries"]})
        self.assertEqual(self.ask("merge", {})[0], 409)  # a demo leaves nothing to merge
        runs = self.ask("runs")[1]
        self.assertEqual((runs[0]["done"], runs[0]["tasks"], runs[0]["demo"]), (3, 3, True))
        self.assertEqual(len(self.ask("replay?run=" + runs[0]["id"])[1]["frames"]), len(state["entries"]))

    def test_no_and_stop_end_a_run(self):
        self.ask("run", {"goal": "x", "demo": True})
        self.until(lambda s: s["app"]["waiting"])
        self.ask("approve", {"yes": False})
        state = self.until(lambda s: not s["app"]["running"])
        self.assertNotIn("claim", {e["kind"] for e in state["entries"]})
        self.ask("run", {"goal": "y", "demo": True})
        self.until(lambda s: s["app"]["waiting"])
        self.ask("approve", {"yes": True})
        self.until(lambda s: "claim" in {e["kind"] for e in s["entries"]})
        self.assertEqual(self.ask("stop", {})[0], 200)
        state = self.until(lambda s: not s["app"]["running"], 15)
        self.assertLess(sum(t["status"] == "done" for t in state["tasks"]), 3)

    def test_the_result_is_shown_and_merged(self):
        with tempfile.TemporaryDirectory() as project:
            _git(project, "init", "-q", "-b", "main")
            _git(project, "commit", "-q", "--allow-empty", "-m", "start")
            _git(project, "checkout", "-q", "-b", "result")
            with open(os.path.join(project, "new.py"), "w") as f:
                f.write("x = 1\n")
            _git(project, "add", "-A"), _git(project, "commit", "-q", "-m", "work"), _git(project, "checkout", "-q", "main")
            self.hub.folder, self.hub.board = project, os.path.join(self.tmp.name, "b.json")
            with open(self.hub.board, "w") as f:
                json.dump({"goal": "g", "harnesses": [], "cpu": None, "demo": False, "tasks": [], "entries": [
                    {"seq": 1, "at": 0, "actor": "manager", "kind": "final", "task_id": None, "text": "ok", "data": {"ok": True, "branch": "result"}}]}, f)
            self.assertIn("+x = 1", self.ask("diff")[1]["diff"])
            self.assertFalse(os.path.exists(os.path.join(project, "new.py")))
            self.assertEqual(self.ask("merge", {})[0], 200)
            self.assertTrue(os.path.exists(os.path.join(project, "new.py")))

    def test_only_noctis_runs_can_be_opened(self):
        with open(os.path.join(self.tmp.name, "secret.json"), "w") as f:
            f.write('{"goal": "secret"}')
        self.assertEqual(self.hub.past("../secret.json"), "")
        self.assertNotIn("secret", json.dumps(self.ask("replay?run=../secret.json")[1]))


class Agents(unittest.TestCase):
    def test_every_agent_says_how_to_connect_it(self):
        self.assertEqual({a["name"] for a in roster()}, {cls().name for cls in KNOWN})
        for a in CONNECT.values():
            self.assertTrue(all(a[k] for k in ("label", "install", "signin", "how", "docs")))

    def test_steps_are_read_from_what_agents_print(self):
        say = lambda *parts: json.dumps({"type": "assistant", "message": {"content": list(parts)}})
        use = lambda name, **given: say({"type": "tool_use", "name": name, "input": given})
        claude, codex = ClaudeCode(), CodexCLI()
        self.assertEqual(claude.step(use("Edit", file_path="/a/b/export.py")), "editing export.py")
        self.assertEqual(claude.step(use("Bash", command="python3 -m unittest")), "running python3 -m unittest")
        self.assertEqual(claude.step(say({"type": "text", "text": "Looking around."})), "Looking around.")
        for line in ("", "not json", '{"type": "assistant"}', '{"type": "assistant", "message": {"content": null}}'):
            self.assertEqual(claude.step(line), "")
        item = lambda kind, **i: json.dumps({"type": kind, "item": i})
        self.assertEqual(codex.step(item("item.completed", type="file_change", changes=[{"path": "/x/stats.py"}])), "editing stats.py")
        self.assertIn("python3 -m unittest", codex.step(item("item.started", type="command_execution", command="bash -lc 'python3 -m unittest'")))

    def test_an_agent_that_stopped_has_nothing_to_check(self):
        entry = lambda n, kind, text, **data: {"seq": n, "at": n, "actor": "a", "kind": kind, "task_id": "t1", "text": text, "data": data}
        board = {"goal": "g", "harnesses": [{"name": "a"}], "cpu": None, "tasks": [{"id": "t1", "title": "x", "assignee": "a", "status": "claimed"}],
                 "entries": [entry(1, "claim", "x"), entry(2, "result", "(limit) out of quota", ok=False)]}
        desk = snapshot(board)["desks"][0]
        self.assertEqual((desk["state"], desk["why"]), ("waiting", "limit"))


class TaskBrowser(unittest.TestCase):
    SNAP = {"goal": "g", "demo": False, "manager": {"state": "managing", "last": ""}, "entries": [], "cpu": None,
            "tasks": [{"id": f"t{i}", "title": f"Task {i}", "instructions": f"Do {i}", "assignee": "claude", "status": "open", "depends_on": [], "files": [], "rounds": 0} for i in (1, 2, 3)],
            "desks": [{"name": "claude", "state": "idle", "task": None, "title": "", "last": "", "done": 0, "doing": "", "since": None, "why": ""}]}

    def text(self, b):
        return [term.plain(l) for l in b.frame(self.SNAP, (100, 26))]

    def test_clicks_and_keys_choose(self):
        b = Browser(lambda: self.SNAP)
        rows = self.text(b)
        b.handle(("click", 6, next(i for i, r in enumerate(rows) if "Task 3" in r)), self.SNAP)
        self.assertIn("Do 3", "\n".join(self.text(b)))
        b.handle(("key", "up"), self.SNAP)
        self.assertIn("Do 2", "\n".join(self.text(b)))
        b.handle(("click", rows[0].index("Agents") + 1, 0), self.SNAP)
        self.assertIn("Claude Code", "\n".join(self.text(b)))
        self.assertEqual(b.handle(("key", "esc"), self.SNAP), "close")

    def test_it_fits_the_window(self):
        for size in ((30, 10), (60, 16), (100, 26), (200, 60)):
            for tab in ("tasks", "agents"):
                frame = Browser(lambda: self.SNAP, tab).frame(self.SNAP, size)
                self.assertLessEqual(len(frame), size[1], (size, tab))
                self.assertLessEqual(max(term.width_of(term.paint(l, size[0], color=False)) for l in frame), size[0], (size, tab))

    def test_mouse_and_keys_are_told_apart(self):
        keys = term.Keys()
        keys.__enter__()
        try:
            with mock.patch.object(keys, "read", return_value="\x1b[<0;12;4M\x1b[<0;12;4m\x1b[<65;1;1Mab\x1b[A\t\x1b[200~\r"):
                self.assertEqual(keys.events(0), [("click", 11, 3), ("wheel", 1, 0, 0), ("text", "ab"), ("key", "up"), ("key", "tab"), ("key", "enter")])
        finally:
            keys.__exit__()


if __name__ == "__main__":
    unittest.main()
