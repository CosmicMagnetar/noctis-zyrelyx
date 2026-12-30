"""Turns a whiteboard file into what the terminal view and the 3D office show:
who is at which desk, what each harness is doing right now, and the log."""

from __future__ import annotations

import copy
import json
import os
import re

STATES = {  # entry kind -> what the harness at that desk is doing
    "claim": "working",
    "note": "working",
    "step": "working",
    "result": "handing in",
    "review": "waiting",
    "sent_back": "sent back",
}


def load(path: str) -> dict:
    if not path or not os.path.exists(path):
        return {"goal": "", "harnesses": [], "cpu": None, "demo": False, "tasks": [], "entries": []}
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def snapshot(board: dict) -> dict:
    tasks = {t["id"]: t for t in board.get("tasks", [])}
    names = [h["name"] for h in board.get("harnesses", [])]
    for t in tasks.values():
        if t["assignee"] not in names:
            names.append(t["assignee"])
    desks = {n: {"name": n, "state": "idle", "task": None, "title": "", "last": "", "done": 0,
                "doing": "", "since": None, "why": ""} for n in names}
    owner = {tid: t["assignee"] for tid, t in tasks.items()}  # who had the task when each entry was written
    manager = {"name": "manager", "state": "idle", "last": ""}

    for e in board.get("entries", []):
        actor, tid = e["actor"], e.get("task_id")
        if e["kind"] == "claim":
            owner[tid] = actor
        if actor in desks:
            d = desks[actor]
            d["state"] = STATES.get(e["kind"], d["state"])
            d["task"] = tid or d["task"]
            d["title"] = tasks.get(tid, {}).get("title", d["title"]) if tid else d["title"]
            d["last"] = e["text"]
            if e["kind"] == "claim":
                d["doing"], d["since"] = "", e["at"]
            elif e["kind"] in ("step", "note"):
                d["doing"] = e["text"]
            elif e["kind"] == "result":
                d["doing"] = ""
                why = re.match(r"\((\w+)\)", e["text"]) if (e.get("data") or {}).get("ok") is False else None
                d["why"] = why.group(1) if why else ""
                if why:
                    d["state"] = "waiting"  # it stopped, so there is nothing to check
        elif actor == "manager":
            manager["last"] = e["text"]
            manager["state"] = "done" if e["kind"] == "final" else "managing"
            if tid and tid in tasks and owner[tid] in desks:
                d = desks[owner[tid]]
                if e["kind"] == "sent_back":
                    d["state"] = "sent back"
                elif e["kind"] == "check":
                    d["state"] = "being checked"
                elif e["kind"] in ("review", "merge") and tasks[tid]["status"] == "done":
                    d["state"] = "idle"
            if e["kind"] == "handoff" and e["data"].get("old") in desks:
                desks[e["data"]["old"]]["state"] = "out"

    for t in tasks.values():
        d = desks.get(t["assignee"])
        if not d:
            continue
        if t["status"] == "done":
            d["done"] += 1
        if t["status"] == "failed":
            d["state"] = "failed" if d["state"] != "out" else "out"
    if any(e["kind"] == "final" for e in board.get("entries", [])):
        for d in desks.values():
            if d["state"] not in ("failed", "out"):
                d["state"] = "done"

    return {
        "goal": board.get("goal", ""),
        "demo": board.get("demo", False),
        "cpu": board.get("cpu"),
        "manager": manager,
        "desks": list(desks.values()),
        "tasks": list(tasks.values()),
        "entries": board.get("entries", [])[-800:],
        "throttled": any(e["kind"] == "throttle" for e in board.get("entries", [])),
    }


def rewind(board: dict, count: int) -> dict:
    """The board as it stood after its first `count` entries, worked out from the log."""
    entries = board.get("entries", [])[:count]
    tasks: dict[str, dict] = {}
    final = {t["id"]: t for t in board.get("tasks", [])}

    def add(tid, assignee):
        t = copy.deepcopy(final.get(tid, {"id": tid, "title": tid}))
        t.update(assignee=assignee, status="open", result="", files=[], rounds=0)
        tasks[tid] = t

    for e in entries:
        data, tid = e.get("data") or {}, e.get("task_id")
        if e["kind"] == "plan":
            for p in data.get("tasks", []):
                add(p["id"], p["assignee"])
            continue
        if not tid:
            continue
        if tid not in tasks:
            add(tid, data.get("assignee") or final.get(tid, {}).get("assignee") or e["actor"])
        t = tasks[tid]
        if e["kind"] == "claim":
            t.update(status="claimed", rounds=data.get("round", 0))
        elif e["kind"] == "assign":
            t["assignee"] = data.get("assignee", t["assignee"])
        elif e["kind"] == "handoff":
            t["assignee"] = data.get("new", t["assignee"])
        elif e["kind"] == "result":
            t.update(result=e["text"], files=data.get("files", []))
        elif e["kind"] == "review" and data.get("verdict") == "accept":
            t["status"] = "done"
        elif e["kind"] == "sent_back":
            t["status"] = "sent_back"
        elif e["kind"] == "error" and e["actor"] == "manager":
            t["status"] = "failed" if t["status"] != "open" else "skipped"
    return {**board, "tasks": list(tasks.values()), "entries": entries}


def replay(board: dict) -> dict:
    """Everything a page needs to play a run back: the log once, and one frame per entry."""
    frames = []
    for n in range(1, len(board.get("entries", [])) + 1):
        snap = snapshot(rewind(board, n))
        snap["cpu"] = None  # not recorded per entry, so not shown
        for t in snap["tasks"]:
            t.pop("result", None)
        del snap["entries"]
        frames.append(snap)
    return {"entries": board.get("entries", []), "frames": frames}
