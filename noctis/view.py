"""Turns a whiteboard file into what the terminal view and the 3D office show:
who is at which desk, what each harness is doing right now, and the log."""

from __future__ import annotations

import json
import os

STATES = {  # entry kind -> what the harness at that desk is doing
    "claim": "working",
    "note": "working",
    "result": "handing in",
    "review": "waiting",
    "sent_back": "sent back",
}


def load(path: str) -> dict:
    if not path or not os.path.exists(path):
        return {"goal": "", "harnesses": [], "cpu": None, "tasks": [], "entries": []}
    with open(path) as f:
        return json.load(f)


def snapshot(board: dict) -> dict:
    tasks = {t["id"]: t for t in board.get("tasks", [])}
    names = [h["name"] for h in board.get("harnesses", [])]
    for t in tasks.values():
        if t["assignee"] not in names:
            names.append(t["assignee"])
    desks = {n: {"name": n, "state": "idle", "task": None, "title": "", "last": "", "done": 0} for n in names}
    manager = {"name": "manager", "state": "idle", "last": ""}

    for e in board.get("entries", []):
        actor, tid = e["actor"], e.get("task_id")
        if actor in desks:
            d = desks[actor]
            d["state"] = STATES.get(e["kind"], d["state"])
            d["task"] = tid or d["task"]
            d["title"] = tasks.get(tid, {}).get("title", d["title"]) if tid else d["title"]
            d["last"] = e["text"]
        elif actor == "manager":
            manager["last"] = e["text"]
            manager["state"] = "done" if e["kind"] == "final" else "managing"
            if tid and tid in tasks and tasks[tid]["assignee"] in desks:
                d = desks[tasks[tid]["assignee"]]
                if e["kind"] == "sent_back":
                    d["state"] = "sent back"
                elif e["kind"] == "review" and tasks[tid]["status"] == "done":
                    d["state"] = "idle"

    for t in tasks.values():
        d = desks.get(t["assignee"])
        if not d:
            continue
        if t["status"] == "done":
            d["done"] += 1
        if t["status"] == "failed":
            d["state"] = "failed"
    if any(e["kind"] == "final" for e in board.get("entries", [])):
        for d in desks.values():
            if d["state"] not in ("failed",):
                d["state"] = "done"

    return {
        "goal": board.get("goal", ""),
        "cpu": board.get("cpu"),
        "manager": manager,
        "desks": list(desks.values()),
        "tasks": list(tasks.values()),
        "entries": board.get("entries", [])[-200:],
        "throttled": any(e["kind"] == "throttle" for e in board.get("entries", [])),
    }
