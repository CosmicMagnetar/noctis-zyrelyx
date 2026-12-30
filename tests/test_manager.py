import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from noctis.cli import DEMO_CHECK
from noctis.cpu import FixedCpu
from noctis.harnesses import ClaudeCode, CodexCLI, Harness, demo_harnesses, short_error, why_failed
from noctis.manager import HarnessBrain, Manager, ProviderBrain, RuleBrain, tidy_plan
from noctis.providers import MockProvider, TokenBudget
from noctis.whiteboard import Whiteboard
from noctis.workspace import GitError, GitWorkspace, SharedFolder, open_workspace


def _git(cwd, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                          cwd=cwd, check=True, capture_output=True, text=True).stdout


def _repo(tmp, test="pass"):
    path = os.path.join(tmp, "project")
    os.makedirs(path)
    with open(os.path.join(path, "a.txt"), "w") as f:
        f.write("one\n")
    with open(os.path.join(path, "test_a.py"), "w") as f:
        f.write(f"import os, unittest\n\n\nclass A(unittest.TestCase):\n    def test_a(self):\n        {test}\n")
    _git(path, "init", "-q")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "start")
    return path


def _manager(tmp, cpu=0.0, harnesses=None, **kw):
    board = Whiteboard(os.path.join(tmp, "board.json"))
    return Manager(harnesses or demo_harnesses(0.05), board, cpu=FixedCpu(cpu), cwd=tmp, **kw), board


def _kinds(board):
    return [(e.kind, e.task_id) for e in board.entries]


class Script(Harness):
    """A harness that runs one line of Python in the task's folder."""

    def __init__(self, name, code, skills=("code",), **kw):
        super().__init__(name, sys.executable, list(skills), **kw)
        self.code = code

    def command(self, prompt):
        return [sys.executable, "-c", self.code, prompt]


class Plan(RuleBrain):
    def __init__(self, *subtasks):
        self.subtasks = list(subtasks)

    def plan(self, goal, harnesses):
        return self.subtasks


class Run(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.tmp = t.name

    def test_full_run_checks_sends_back_hands_over_and_merges(self):
        repo = _repo(self.tmp)
        mgr, board = _manager(self.tmp, check=DEMO_CHECK, workspace=GitWorkspace(repo, "r1"))
        self.assertIsNotNone(mgr.run("Add a CSV export"))
        self.assertTrue(mgr.succeeded)
        self.assertEqual([t.status for t in board.tasks.values()], ["done"] * 3)
        checks = [e.data["ok"] for e in board.entries if e.kind == "check" and e.task_id == "t1"]
        self.assertEqual(checks, [False, True])             # the bug was caught by running the tests
        self.assertIn(("sent_back", "t1"), _kinds(board))
        self.assertIn(("handoff", "t3"), _kinds(board))     # out of quota, someone else took over
        self.assertEqual(board.tasks["t3"].assignee, "fake-coder")
        self.assertIn("note", [e.kind for e in board.entries])
        # the user's branch is untouched, the result branch has the work, nothing else is left behind
        self.assertEqual(sorted(f for f in os.listdir(repo) if f != ".git"), ["a.txt", "test_a.py"])
        self.assertIn("members_csv.py", _git(repo, "ls-tree", "--name-only", "noctis/r1/result"))
        self.assertEqual(_git(repo, "branch", "--list", "noctis/*").split(), ["noctis/r1/result"])
        self.assertEqual(len(_git(repo, "worktree", "list").splitlines()), 1)
        with open(os.path.join(self.tmp, "board.json")) as f:
            self.assertEqual(json.load(f)["entries"][-1]["kind"], "final")

    def test_check_that_already_failed_judges_the_whole_and_adds_a_repair(self):
        repo = _repo(self.tmp, test="self.assertTrue(os.path.exists('fixed.txt'))")
        fixer = Script("fixer", "import sys\nif 'Repair' in sys.argv[1]: open('fixed.txt','w').write('x')\nprint('ok')")
        mgr, board = _manager(self.tmp, harnesses=[fixer], check=DEMO_CHECK, workspace=GitWorkspace(repo, "r4"),
                              brain=Plan({"id": "t1"}))
        mgr.run("x")
        self.assertNotIn("sent_back", [e.kind for e in board.entries])
        self.assertEqual({t.id: t.status for t in board.tasks.values()}, {"t1": "done", "fix": "done"})
        self.assertTrue(mgr.succeeded)

    def test_busy_cpu_queues_instead_of_parallel(self):
        mgr, board = _manager(self.tmp, cpu=99.0)
        mgr.run("x")
        kinds = _kinds(board)
        self.assertIn(("throttle", None), kinds)
        self.assertLess(kinds.index(("review", "t1")), kinds.index(("claim", "t2")))

    def test_task_waits_for_what_it_needs(self):
        mgr, board = _manager(self.tmp)
        mgr.run("x")
        kinds = _kinds(board)
        for before in ("t1", "t2"):
            self.assertLess(kinds.index(("review", before)), kinds.index(("claim", "t3")))

    def test_user_can_move_tasks_and_cancel(self):
        answers = iter(["t1=fake-writer", "use Python", "n"])
        mgr, board = _manager(self.tmp, ask=lambda _q: next(answers))
        self.assertIsNone(mgr.run("x"))
        self.assertEqual(board.tasks["t1"].assignee, "fake-writer")
        self.assertEqual(mgr.extra, "use Python")
        self.assertNotIn("claim", [e.kind for e in board.entries])

    def test_api_brain_falls_back_to_rules_when_reply_unreadable(self):
        mgr, board = _manager(self.tmp, brain=ProviderBrain(MockProvider(TokenBudget(5000))))
        mgr.run("x")
        self.assertEqual(len(board.tasks), 3)

    def test_api_brain_out_of_tokens_mid_run_does_not_hang(self):
        budget = TokenBudget(10)
        budget.add(10)
        brain = ProviderBrain(MockProvider(budget))
        brain.plan = RuleBrain().plan
        mgr, board = _manager(self.tmp, brain=brain)
        mgr.run("x")
        self.assertTrue(all(t.status == "done" for t in board.tasks.values()))

    def test_crash_is_tried_once_more_then_handed_over(self):
        bad = Script("bad", "raise SystemExit('boom')", ["code", "tests"])
        good = Script("good", "print('ok')", ["docs"])
        mgr, board = _manager(self.tmp, harnesses=[bad, good], brain=Plan({"id": "t1", "assignee": "bad"}))
        mgr.run("x")
        claims = [e.actor for e in board.entries if e.kind == "claim"]
        self.assertEqual(claims, ["bad", "bad", "good"])
        self.assertTrue(mgr.succeeded)

    def test_nobody_left_fails_and_skips_what_builds_on_it(self):
        out = Script("out", "raise SystemExit('usage limit reached')")
        mgr, board = _manager(self.tmp, harnesses=[out],
                              brain=Plan({"id": "t1"}, {"id": "t2", "needs": ["t1"]}))
        mgr.run("x")
        self.assertEqual([t.status for t in board.tasks.values()], ["failed", "skipped"])
        self.assertFalse(mgr.succeeded)

    def test_error_inside_noctis_fails_the_task_instead_of_hanging(self):
        mgr, board = _manager(self.tmp, harnesses=[Script("a", "print('ok')")], brain=Plan({"id": "t1"}))
        mgr.brain.review = lambda *a: 1 / 0
        mgr.run("x")
        self.assertEqual(board.tasks["t1"].status, "failed")

    def test_conflicting_work_is_sent_back_and_kept_when_not_solved(self):
        repo = _repo(self.tmp)
        write = "import sys,time; time.sleep(%s); open('a.txt','w').write('%s\\n'); print('ok')"
        a, b = Script("a", write % (0, "from a")), Script("b", write % (0.6, "from b"))
        mgr, board = _manager(self.tmp, harnesses=[a, b], workspace=GitWorkspace(repo, "r2"),
                              brain=Plan({"id": "t1", "assignee": "a"}, {"id": "t2", "assignee": "b"}))
        mgr.run("x")
        sent = [e for e in board.entries if e.kind == "sent_back"]
        self.assertEqual([e.task_id for e in sent], ["t2"])
        self.assertIn("a.txt", sent[0].text)
        self.assertEqual(board.tasks["t2"].status, "done")  # the second try wrote a clean file
        self.assertEqual(_git(repo, "show", "noctis/r2/result:a.txt"), "from b\n")

    def test_message_from_the_office_reaches_the_harness(self):
        mgr, board = _manager(self.tmp, harnesses=[Script("a", "import sys; print(sys.argv[1])")], brain=Plan({"id": "t1"}))
        Whiteboard.append_note(board.path, "user", "use tabs", to="a")
        Whiteboard.append_note(board.path, "user", "not for you", to="b")
        mgr.run("x")
        self.assertIn("Message from the user: use tabs", board.tasks["t1"].result)
        self.assertNotIn("not for you", board.tasks["t1"].result)

    def test_stop_ends_running_harnesses_and_keeps_their_work(self):
        repo = _repo(self.tmp)
        slow = Script("slow", "import time; open('half.txt','w').write('x'); time.sleep(60)")
        mgr, board = _manager(self.tmp, harnesses=[slow], workspace=GitWorkspace(repo, "r3"),
                              brain=Plan({"id": "t1"}, {"id": "t2", "needs": ["t1"]}))
        threading.Timer(1, mgr.stop).start()
        start = time.time()
        mgr.run("x")
        self.assertLess(time.time() - start, 10)
        self.assertEqual([t.status for t in board.tasks.values()], ["failed", "skipped"])
        self.assertIn("half.txt", _git(repo, "ls-tree", "--name-only", "noctis/r3/t1"))

    def test_timeout(self):
        h = Script("slow", "import time; time.sleep(60)", timeout=1)
        r = h.run("x", self.tmp)
        self.assertEqual((r.ok, r.kind), (False, "timeout"))

    def test_folder_without_git_is_shared(self):
        self.assertIsInstance(open_workspace(self.tmp, "r"), SharedFolder)


class PlanTidying(unittest.TestCase):
    def test_bad_plans_become_runnable(self):
        tasks = tidy_plan([{"id": "t1", "needs": ["t2"]}, {"id": "t1", "assignee": "nobody", "needs": ["t1", "zz"]},
                           "junk", {"id": "../x", "title": None}], ["a", "b"])
        self.assertEqual([t.id for t in tasks], ["t1", "t1x", "x"])
        self.assertEqual([t.needs for t in tasks], [[], ["t1"], []])
        self.assertTrue(all(t.assignee in ("a", "b") for t in tasks))
        self.assertEqual(tidy_plan("nope", ["a"]), [])


class Adapters(unittest.TestCase):
    def test_claude_command_and_parse(self):
        h = ClaudeCode(model="sonnet")
        cmd = h.command("do it")
        self.assertEqual(cmd[:3], ["claude", "-p", "do it"])
        self.assertEqual(cmd[cmd.index("--model") + 1], "sonnet")
        self.assertEqual(h.parse(json.dumps({"result": "done", "is_error": False})), "done")
        limit = json.dumps({"result": "You've hit your usage limit", "is_error": True})
        self.assertEqual(h.parse(limit), "")
        self.assertEqual(why_failed(h.error_in(limit)), "limit")

    def test_questions_cannot_change_files(self):
        self.assertEqual(ClaudeCode().ask_command("q")[-2:], ["--tools", ""])
        self.assertIn("read-only", CodexCLI().ask_command("q"))

    def test_brain_harness_that_fails_falls_back_to_rules(self):
        brain = HarnessBrain(Script("a", "raise SystemExit(1)"), ".")
        self.assertEqual(len(brain.plan("g", demo_harnesses())), 3)

    def test_reasons(self):
        log = "Write a login form for error 429\nwarning: Model metadata not found\nERROR: The 'x' model is not supported\n"
        self.assertEqual(short_error(log * 2), "ERROR: The 'x' model is not supported")
        self.assertEqual(why_failed(short_error(log)), "model")
        for text, kind in [("Error 429 Too Many Requests", "limit"), ("Not logged in. Please run /login", "signin"),
                           ('{"code": 403, "message": "The free tier is not available for this project"}', "signin"),
                           ("Segmentation fault", "crash")]:
            self.assertEqual(why_failed(text), kind)


class Safety(unittest.TestCase):
    def test_a_git_problem_never_falls_back_to_the_users_own_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            who = ["-c", "user.name=t", "-c", "user.email=t@localhost"]
            for a in (["init", "-q"], [*who, "commit", "-q", "--allow-empty", "-m", "start"], ["branch", "noctis/same/result"]):
                subprocess.run(["git", *a], cwd=tmp, check=True, capture_output=True)
            with self.assertRaises(GitError):
                open_workspace(tmp, "same")


class Notes(unittest.TestCase):
    def test_two_tasks_can_collect_notes_at_the_same_moment(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Whiteboard(os.path.join(tmp, "board.json"))
            Whiteboard.append_note(board.path, "a", "hello")
            seen = []
            other = threading.Thread(target=lambda: seen.append(board.merge_notes()))
            with board._lock:  # the other thread arrives while this one is collecting
                other.start()
                time.sleep(0.2)
                self.assertEqual(board.merge_notes(), 1)
            other.join(5)
            self.assertEqual(seen, [0])


if __name__ == "__main__":
    unittest.main()
