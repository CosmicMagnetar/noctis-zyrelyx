"""A pretend harness for demos and tests. No model runs here.

From Noctis's side it behaves like a real one: a separate process that takes a
prompt, posts notes from its own terminal, changes files and prints a summary.
What it writes is scripted: whatever the goal says, the stand-ins build the
same small CSV export. The mistakes are scripted too (a bug on the first try, a
usage limit), but the manager catches them with the same code as in a real run.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

CODE = '''"""Export club members as CSV."""
import csv
import io


def members_to_csv(members):
    out = io.StringIO()
    {writer}
    return out.getvalue()
'''
BUGGY = '''out.write("name,email\\n")
    for m in members:
        out.write(m["name"] + "," + m["email"] + "\\n")'''
FIXED = '''rows = csv.DictWriter(out, ["name", "email"], lineterminator="\\n")
    rows.writeheader()
    rows.writerows(members)'''
TEST = '''import unittest

from members_csv import members_to_csv


class MembersCsv(unittest.TestCase):
    def test_plain_row(self):
        self.assertEqual(members_to_csv([{"name": "Asha", "email": "a@x.org"}]), "name,email\\nAsha,a@x.org\\n")

    def test_comma_in_name_is_quoted(self):
        self.assertIn('"Rao, Asha"', members_to_csv([{"name": "Rao, Asha", "email": "a@x.org"}]))
'''
DOCS = """# Members CSV export

`members_to_csv(members)` takes a list of `{"name", "email"}` rows and returns CSV text.
Names with commas or quotes are escaped.
"""


def _write(name: str, text: str) -> None:
    with open(name, "w", encoding="utf-8") as f:
        f.write(text)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--act", choices=["code", "docs", "review", "limit"], default="review")
    p.add_argument("--delay", type=float, default=0.3)
    a = p.parse_args()

    board, task = os.environ.get("NOCTIS_BOARD"), os.environ.get("NOCTIS_TASK_ID")
    first_try = os.environ.get("NOCTIS_ROUND", "0") == "0"

    def note(text: str) -> None:
        if board:
            from noctis.whiteboard import Whiteboard
            Whiteboard.append_note(board, a.name, text, task)

    if a.act == "limit":
        time.sleep(a.delay / 2)
        print("You've hit your usage limit (scripted, for the demo)", file=sys.stderr)
        return 1
    # a harness that takes over someone else's task does that task, not its own act
    title = a.prompt.split("Instructions:")[0]
    repairing = "Repair the combined result" in title
    building = a.act == "code" and ("Build it" in title or repairing)
    first_try = first_try and not repairing
    def step(text: str) -> None:  # real harnesses report their steps like this too, each in its own format
        print(f"step: {text}", flush=True)

    note("reading the task" if first_try else "fixing what the check found")
    step("reading the project's files")
    time.sleep(a.delay)
    if building:
        step("writing members_csv.py")
        _write("members_csv.py", CODE.format(writer=BUGGY if first_try else FIXED))
        step("writing test_members_csv.py")
        _write("test_members_csv.py", TEST)
        note("wrote members_csv.py and its tests")
        time.sleep(a.delay)
        print("Added members_to_csv() with two tests." if first_try else
              "Switched to csv.DictWriter so commas in names are quoted.")
    elif a.act == "docs":
        step("writing EXPORT.md")
        _write("EXPORT.md", DOCS)
        time.sleep(a.delay)
        print("Wrote EXPORT.md with usage and the escaping rule.")
    else:
        step("comparing the code with the docs")
        time.sleep(a.delay)
        print("Read the code and the docs together; they agree. No changes needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
