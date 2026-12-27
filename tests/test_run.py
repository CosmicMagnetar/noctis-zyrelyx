import json
import unittest

from noctis.agents import parse_json
from noctis.cli import build, main
from noctis.providers import BudgetExceeded


class FirstRun(unittest.TestCase):
    def test_manager_splits_reviews_and_finishes(self):
        manager, board, budget = build("mock", workers=2, token_cap=20000)
        final = manager.run("Write a one-page guide to composting")
        kinds = [e.kind for e in board.events]
        self.assertEqual(kinds[0], "goal")
        self.assertIn("plan", kinds)
        self.assertEqual(kinds.count("assign"), 2)
        self.assertIn("revise", kinds)  # mock sends t2 back once
        self.assertEqual(kinds[-1], "final")
        self.assertTrue(all(t.accepted for t in manager.tasks))
        self.assertEqual({t.assignee for t in manager.tasks}, {"worker-1", "worker-2"})
        self.assertTrue(final)
        self.assertGreater(budget.used, 0)
        json.loads(board.to_json())

    def test_token_cap_stops_run(self):
        manager, _, _ = build("mock", workers=2, token_cap=50)
        with self.assertRaises(BudgetExceeded):
            manager.run("anything")

    def test_parse_json_handles_fences(self):
        self.assertEqual(parse_json('```json\n{"a": 1}\n```'), {"a": 1})

    def test_missing_key_is_clear_error(self):
        import os
        os.environ.pop("GEMINI_API_KEY", None)
        self.assertEqual(main(["goal", "--provider", "gemini"]), 2)


if __name__ == "__main__":
    unittest.main()
