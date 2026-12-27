import json
import os
import tempfile
import unittest

from noctis.cpu import FixedCpu
from noctis.harnesses import ClaudeCode, demo_harnesses
from noctis.manager import Manager, ProviderBrain, RuleBrain
from noctis.providers import MockProvider, TokenBudget
from noctis.whiteboard import Whiteboard


def _manager(tmp, cpu=0.0, ask=None, brain=None):
    board = Whiteboard(os.path.join(tmp, "board.json"))
    return Manager(demo_harnesses(), board, brain or RuleBrain(), FixedCpu(cpu), cwd=tmp, ask=ask), board


class Run(unittest.TestCase):
    def test_splits_by_skill_runs_sends_back_and_finishes(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr, board = _manager(tmp)
            self.assertIsNotNone(mgr.run("Add a CSV export"))
            kinds = [e.kind for e in board.entries]
            self.assertEqual(board.tasks["t1"].assignee, "fake-coder")   # code task -> coder
            self.assertEqual(board.tasks["t2"].assignee, "fake-writer")  # docs task -> writer
            self.assertIn("sent_back", kinds)                            # writer fails its first try
            self.assertIn("note", kinds)                                 # harness wrote to the board itself
            self.assertTrue(all(t.status == "done" for t in board.tasks.values()))
            saved = json.load(open(os.path.join(tmp, "board.json")))
            self.assertEqual(saved["entries"][-1]["kind"], "final")

    def test_busy_cpu_queues_instead_of_parallel(self):
        with tempfile.TemporaryDirectory() as tmp:
            mgr, board = _manager(tmp, cpu=99.0)
            mgr.run("Add a CSV export")
            kinds = [e.kind for e in board.entries]
            self.assertIn("throttle", kinds)
            # one at a time: t2 is not claimed before t1 is reviewed
            seq = [(e.kind, e.task_id) for e in board.entries]
            self.assertLess(seq.index(("review", "t1")), seq.index(("claim", "t2")))

    def test_user_can_move_tasks_and_cancel(self):
        answers = iter(["t1=fake-writer", "use Python", "n"])
        with tempfile.TemporaryDirectory() as tmp:
            mgr, board = _manager(tmp, ask=lambda _q: next(answers))
            self.assertIsNone(mgr.run("x"))
            self.assertEqual(board.tasks["t1"].assignee, "fake-writer")
            self.assertEqual(mgr.extra, "use Python")
            self.assertNotIn("claim", [e.kind for e in board.entries])

    def test_api_brain_falls_back_to_rules_when_reply_unreadable(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = ProviderBrain(MockProvider(TokenBudget(5000)))
            mgr, board = _manager(tmp, brain=brain)
            mgr.run("x")
            self.assertEqual(len(board.tasks), 2)


class ClaudeAdapter(unittest.TestCase):
    def test_command_and_parse(self):
        h = ClaudeCode(model="sonnet")
        cmd = h.command("do it")
        self.assertEqual(cmd[:3], ["claude", "-p", "do it"])
        self.assertIn("--output-format", cmd)
        self.assertEqual(cmd[cmd.index("--model") + 1], "sonnet")
        self.assertEqual(h.parse(json.dumps({"result": "done", "is_error": False})), "done")
        self.assertEqual(h.parse(json.dumps({"result": "login needed", "is_error": True})), "")


if __name__ == "__main__":
    unittest.main()
