"""Builds the hosted demo: the same office page as the local app, playing recorded runs.

`examples/<name>.json` holds whiteboards saved from real runs and `examples/runs.json`
says what to call them. A run marked "live" is made on the spot by `api/demo.py`.
"""

from __future__ import annotations

import json
import os
import shutil

from .server import WEB
from .view import load, replay

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def build(out: str) -> str:
    examples = os.path.join(ROOT, "examples")
    shutil.copytree(WEB, out, dirs_exist_ok=True)
    with open(os.path.join(examples, "runs.json"), encoding="utf-8") as f:
        site = json.load(f)
    for run in site["runs"]:
        if run.get("live"):
            continue
        board = load(os.path.join(examples, run["url"]))
        if not board["entries"]:
            raise SystemExit(f"error: examples/{run['url']} has no run in it")
        with open(os.path.join(out, run["url"]), "w", encoding="utf-8") as f:
            json.dump(replay(board), f)
    shutil.copy(os.path.join(examples, "runs.json"), out)
    return out
