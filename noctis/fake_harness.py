"""A pretend harness for demos and tests.

It behaves like a real harness from Noctis's side: it is a separate process,
takes a prompt, writes a note to the whiteboard from its own terminal, and
prints a result. With --fail-first it fails the first time it sees a task,
so the demo shows the manager sending work back.
"""

import argparse
import os
import sys
import time


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--name", required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--delay", type=float, default=0.3)
    p.add_argument("--fail-first", action="store_true")
    a = p.parse_args()

    board = os.environ.get("NOCTIS_BOARD")
    task = os.environ.get("NOCTIS_TASK_ID")
    if board:
        from noctis.whiteboard import Whiteboard
        Whiteboard.append_note(board, a.name, "picked up the task, working", task)
    time.sleep(a.delay)

    if a.fail_first and os.environ.get("NOCTIS_ROUND", "0") == "0":
        return 0  # no output: the manager treats this as weak work and sends it back
    line = next((l for l in a.prompt.splitlines() if l.startswith("Your task")), "the task")
    print(f"[{a.name}] did {line.split(':', 1)[-1].strip()} (stand-in harness, no files changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
