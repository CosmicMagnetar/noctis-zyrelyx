"""Noctis itself in the terminal: a small moon-headed robot whose face follows what really happens.

Its moods come from the whiteboard, so a worried look means that a check failed and not that a timer went off.
It appears above the live panel of a run, in the welcome, and in a room of its own (`/pet`). `/pet off` or
NOCTIS_PET=off hides it.
"""

from __future__ import annotations

import os
import time

from . import term
from .term import FullScreen, Keys, Line, Screen, clean, fill, pixels, wrap

COLORS = {"a": "ffd890", "b": "ffc76b", "c": "e2913a", "v": "121a26", "w": "fff6e2", "y": "ffc76b", "s": "ffe9bd",
          "p": "f08a9b", "u": "7cc4ff", "g": "7ddc9a", "r": "ff6f7d"}
HEAD = [".......s........", "......sss.......", ".......s........", ".....cbaaaa.....", "...ccbaaaaaaa...", "..ccbaaaaaaaaa..",
        *[".ccb0000000000a."] * 6, "..ccbaaaaaaaaa..", "...ccbaaaaaaa...", ".....cbaaaa.....", "." * 16]
SMALL = ["...cbaaaaa..", ".ccbaaaaaaa.", *["cb00000000aa"] * 4, ".ccbaaaaaaa.", "...cbaaaaa.."]

# what the visor shows: ten by six on the big face, eight by four on the small one
BIG = {
    "open": [".." * 5, "..ww..ww..", "..ww..ww..", "..ww..ww..", "..ww..ww..", ".." * 5],
    "blink": [".." * 5, ".." * 5, ".." * 5, "..ww..ww..", ".." * 5, ".." * 5],
    "left": [".." * 5, ".ww..ww...", ".ww..ww...", ".ww..ww...", ".ww..ww...", ".." * 5],
    "right": [".." * 5, "...ww..ww.", "...ww..ww.", "...ww..ww.", "...ww..ww.", ".." * 5],
    "up": ["...ww..ww.", "...ww..ww.", "...ww..ww.", ".." * 5, ".." * 5, ".." * 5],
    "down": [".." * 5, ".." * 5, ".." * 5, "..ww..ww..", "..ww..ww..", "..ww..ww.."],
    "focus": [".." * 5, ".." * 5, "..ww..ww..", "..ww..ww..", ".." * 5, ".." * 5],
    "focus2": [".." * 5, ".." * 5, "...ww..ww.", "...ww..ww.", ".." * 5, ".." * 5],
    "scan": [".." * 5, "..uu..uu..", "..uu..uu..", "..uu..uu..", ".." * 5, "uuu......."],
    "scan2": [".." * 5, "..uu..uu..", "..uu..uu..", "..uu..uu..", ".." * 5, ".......uuu"],
    "happy": [".." * 5, "..w....w..", ".w.w..w.w.", ".w.w..w.w.", "p........p", "....ww...."],
    "wink": [".." * 5, "..ww......", "..ww......", "..ww..www.", "p........p", "....ww...."],
    "worried": [".........u", "..w....w.u", ".ww....ww.", ".." * 5, "....ww....", "...w..w..."],
    "sad": [".." * 5, ".www..www.", "..w....w..", "..u.......", "....ww....", "...w..w..."],
    "surprised": [".www..www.", ".w.w..w.w.", ".w.w..w.w.", ".www..www.", ".." * 5, "....ww...."],
    "love": [".r.r..r.r.", ".rrr..rrr.", ".rrr..rrr.", "..r....r..", "p........p", "....ww...."],
    "stars": ["..y....y..", ".yyy..yyy.", "..y....y..", ".." * 5, "p..w..w..p", "....ww...."],
    "sleep": [".." * 5, ".." * 5, ".." * 5, ".www..www.", ".." * 5, ".." * 5],
    "dizzy": [".." * 5, ".w.w..w.w.", "..w....w..", ".w.w..w.w.", ".." * 5, "...w.w.w.."],
}
LITTLE = {
    "open": ["." * 8, "..w..w..", "..w..w..", "." * 8], "blink": ["." * 8, "." * 8, "..w..w..", "." * 8],
    "left": ["." * 8, ".w..w...", ".w..w...", "." * 8], "right": ["." * 8, "...w..w.", "...w..w.", "." * 8],
    "up": ["...w..w.", "...w..w.", "." * 8, "." * 8], "down": ["." * 8, "." * 8, "..w..w..", "..w..w.."],
    "focus": ["." * 8, ".ww..ww.", "." * 8, "." * 8], "focus2": ["." * 8, "..ww..ww", "." * 8, "." * 8],
    "scan": ["." * 8, "..u..u..", "..u..u..", "uu......"], "scan2": ["." * 8, "..u..u..", "..u..u..", "......uu"],
    "happy": [".w....w.", "w.w..w.w", "." * 8, "p..ww..p"], "wink": [".w......", ".w..www.", "." * 8, "p..ww..p"],
    "worried": [".w....wu", "ww....ww", "." * 8, "..ww...."], "sad": [".ww..ww.", "..w..w..", "..u.....", "...ww..."],
    "surprised": [".ww..ww.", ".ww..ww.", "." * 8, "...ww..."], "love": ["r.r..r.r", "rrr..rrr", ".r....r.", "...ww..."],
    "stars": [".y....y.", "yyy..yyy", ".y....y.", "...ww..."], "sleep": ["." * 8, "." * 8, "www..www", "." * 8],
    "dizzy": ["w.w..w.w", ".w....w.", "w.w..w.w", "." * 8],
}
WORDS = {"open": "watching", "think": "thinking", "focus": "on it", "scan": "checking", "happy": "happy", "wink": "pleased", "worried": "worried",
         "sad": "sorry", "surprised": "surprised", "love": "loved", "stars": "proud", "sleep": "dozing", "dizzy": "dizzy", "down": "listening"}


def look(mood: str, now: float) -> str:
    """The face to draw for a mood at this moment: eyes blink, wander, read and scan."""
    beat = now % 5
    if mood == "open":
        return "blink" if beat < 0.16 else "left" if 1.6 < beat < 2.4 else "right" if 2.4 <= beat < 3.2 else "open"
    if mood == "think":
        return "blink" if beat < 0.16 else "up" if beat < 3.6 else "left"
    if mood == "focus":
        return "blink" if beat < 0.16 else "focus2" if int(now * 1.5) % 2 else "focus"
    if mood == "scan":
        return "scan2" if int(now * 3) % 2 else "scan"
    if mood in ("happy", "love", "stars", "worried", "surprised", "down"):
        return "blink" if 2.5 < beat < 2.64 else mood
    return mood


def picture(face: str, small: bool = False, scale: int = 1) -> list[Line]:
    """The head with this face, as lines for the terminal."""
    art, shape = (iter((LITTLE if small else BIG)[face]), SMALL if small else HEAD)
    size = 8 if small else 10
    rows = [r.replace("0" * size, next(art).replace(".", "v")) if "0" in r else r for r in shape]
    if scale > 1:
        rows = ["".join(c * scale for c in r) for r in rows for _ in range(scale)]
    return pixels(rows, COLORS)


def shown(screen: Screen, height: int = 24) -> bool:
    """Whether there is room and colour for it, and it isn't switched off."""
    size = screen.size
    return os.environ.get("NOCTIS_PET", "").lower() not in ("off", "0", "no") and screen.color and (term._MANY or term._TRUE) \
        and size[0] >= 64 and size[1] >= height


def card(mood: str, text: str, now: float, width: int) -> list[Line]:
    """The small face with what it says beside it: always four lines."""
    face = picture(look(mood, now), small=True)
    said = wrap(text, min(width, 104) - 22, 2) + ["", ""]
    nap = "  " + "z" * (1 + int(now * 1.5) % 3) if mood == "sleep" else ""
    beside = [[], [("Noctis", "bold yellow"), (f"  {WORDS.get(mood, mood)}{nap}", "dim")], [(said[0], "")], [(said[1], "")]]
    return [[("   ", ""), *f, ("   ", ""), *b] for f, b in zip(face, beside)]


def names(who: list[str]) -> str:
    return " and ".join([", ".join(who[:-1]), who[-1]] if len(who) > 1 else who)


class Companion:
    """Keeps a mood: a reaction to the last thing that happened, for a few seconds, or else how things stand."""

    def __init__(self):
        self._until, self._mood, self._text = 0.0, "open", ""
        self._last, self._pets, self._petted = time.time(), 0, 0.0

    def feel(self, mood: str, text: str, seconds: float = 5, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._mood, self._text, self._until, self._last = mood, text, now + seconds, now

    def pet(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._pets = self._pets + 1 if now - self._petted < 4 else 1
        self._petted = now
        mood, text = [("happy", "Oh! Hello."), ("wink", "That's nice. Keep going."), ("love", "You're my favourite human in this terminal."),
                      ("dizzy", "Whoa. The room is spinning.")][min(self._pets, 4) - 1]
        self.feel(mood, text, 3.5, now)

    def react(self, e: dict, now: float | None = None) -> None:
        """Take in one whiteboard entry."""
        kind, data, who, tid = e["kind"], e.get("data") or {}, clean(e["actor"]), e.get("task_id")
        if kind == "plan":
            self.feel("open", "Here's how I'd split it.", 3, now)
        elif kind == "claim" and not data.get("round"):
            self.feel("focus", f"{who} starts on {tid}.", 3, now)
        elif kind == "claim":
            self.feel("focus", f"{who} has another go at {tid}. I kept the exact reason it came back.", 4, now)
        elif kind == "result" and data.get("ok") is not False:
            self.feel("scan", f"{who} says {tid} is ready. Let me see for myself.", 4, now)
        elif kind == "check":
            where = f"{tid} " if tid else "The whole result "
            if data.get("ok"):
                self.feel("happy", f"{where}passes your check. I ran it myself.", 4, now)
            else:
                self.feel("worried", f"{where}doesn't pass your check yet.", 6, now)
        elif kind == "merge":
            self.feel("wink", f"{tid} is in.", 4, now)
        elif kind == "sent_back":
            self.feel("worried", f"{tid} goes back, with the real output.", 5, now)
        elif kind == "handoff":
            self.feel("surprised", f"{clean(data.get('old', 'An agent'))} can't go on. {clean(data.get('new', 'Another'))} takes over.", 6, now)
        elif kind == "error":
            self.feel("sad", "Something needs you. The reason is above.", 7, now)
        elif kind == "message":
            self.feel("down", f"Got it. {clean(data.get('to') or 'Everyone')} will see that at the next task or try.", 5, now)
        elif kind == "throttle":
            self.feel("sleep", "Your computer is busy, so they take turns for now.", 4, now)

    def state(self, snap: dict, now: float, waiting: bool = False, stopping: bool = False) -> tuple[str, str]:
        """Mood and words for this moment of a run."""
        if stopping:
            return "sad", "Stopping. Unfinished work stays on its own branch."
        if now < self._until:
            return self._mood, self._text
        if waiting:
            return "down", "Does this split look right to you?"
        if not snap["tasks"]:
            return "think", "Reading your goal and working out who should do what."
        busy = {s: [clean(d["name"]) for d in snap["desks"] if d["state"] == s] for s in ("being checked", "working", "sent back")}
        if busy["being checked"]:
            return "scan", f"Checking what {names(busy['being checked'])} handed in."
        at_work = busy["working"] + busy["sent back"]
        if at_work and now - self._last > 90:
            return "sleep", f"Quiet night. {names(at_work)} still at it; I wake up when something happens."
        if at_work:
            return "focus", f"{names(at_work)} {'are' if len(at_work) > 1 else 'is'} working." + (" Side by side." if len(at_work) > 1 else "")
        return "open", "Keeping an eye on things."

    def lines(self, snap: dict, now: float, width: int, waiting: bool = False, stopping: bool = False) -> list[Line]:
        return [[], *card(*self.state(snap, now, waiting, stopping), now, width)]


def ending(snap: dict, ok: bool) -> tuple[str, str]:
    """How it feels about a finished run."""
    done, all_ = sum(t["status"] == "done" for t in snap["tasks"]), len(snap["tasks"])
    if ok:
        return "stars", f"All {all_} accepted. Good night's work." if all_ > 1 else "Accepted. Good night's work."
    return ("worried", f"{done} of {all_} made it. The rest needs you.") if done else ("sad", "Nothing I could accept this time. Your branch is as it was.")


class Room:
    """`/pet`: the companion large, to pet, feed, wake and ask how things stand."""

    HELP = "click or p pet · s feed a star · d dance · t how are things? · z nap · Esc back"

    def __init__(self, news: str):
        self.news, self.me = news, Companion()
        self.dance = self.star = self.nap = 0.0
        self.box = (0, 0, 0, 0)
        self.fed = 0
        self.me.feel("happy", "You came to see me!", 4)

    def face(self, now: float) -> tuple[str, str]:
        if self.star and now >= self.star:
            self.star, self.fed = 0.0, self.fed + 1
            self.me.feel("stars", "Crunchy. Tastes like Orion." if self.fed == 1 else f"That's {self.fed} stars. I glow in the dark now.", 4, now)
        if self.star:
            return "up", "Ooh. A star!"
        if now < self.dance:
            return ("happy", "wink")[int(now * 3) % 2], "♪ all tests passing, all night long ♪"
        if now < self.me._until:
            return look(self.me._mood, now), self.me._text
        if self.nap or now - self.me._last > 25:
            return "sleep", "z" * (1 + int(now * 1.5) % 3)
        return look("open", now), "I check the work, so you can sleep."

    def draw(self, size: tuple[int, int], now: float) -> list[Line]:
        width, height = size
        face, text = self.face(now)
        head = picture(face, scale=2 if width >= 60 and height >= 24 else 1)
        wide = sum(len(t) for t, _ in head[0])
        sway = [0, 2, 3, 2, 0, -2, -3, -2][int(now * 8) % 8] if now < self.dance else 0
        left, top = max(0, (width - wide) // 2 + sway), max(1, (height - 6 - len(head)) // 2) + (int(now * 4) % 2 if now < self.dance else 0)
        self.box = (left, top, left + wide, top + len(head))
        rows = [[(" ", "")] * width for _ in range(height)]
        for i in range(width * height // 45):  # the night sky
            x, y = (i * 7919 + 13) % width, (i * 104729 + 7) % max(1, height - 5)
            bright = (i + int(now)) % 7 == 0
            rows[y][x] = ("✦" if bright and i % 3 == 0 else "·", "yellow" if bright else "dim")
        for y, line in enumerate(head):
            cells = [(c, s) for t, s in line for c in t]
            for x, cell in enumerate(cells):
                if cell[0] != " " and top + y < height and left + x < width:
                    rows[top + y][left + x] = cell
        if self.star:
            y = int((1 - (self.star - now) / 1.2) * (top + 1))
            rows[max(0, min(height - 1, y))][min(width - 1, left + wide // 2)] = ("★", "bold yellow")
        out = [list(r) for r in rows]
        for row, said, style in ((height - 4, text, "bold"), (height - 2, self.HELP, "dim")):
            said = term.clip(said, width - 2)
            out[max(0, row)] = fill([(" " * ((width - term.width_of(said)) // 2), ""), (said, style)], width)
        return out

    def handle(self, event: tuple, now: float) -> bool:
        """Take one key or click. False when it's time to go back."""
        asleep = self.nap or now - self.me._last > 25
        kind, what = event[0], event[1]
        if kind == "key" and what in ("esc", "stop", "enter") or kind == "text" and what.lower() == "q":
            return False
        self.nap = 0.0
        if kind == "click":
            x, y = event[1], event[2]
            x1, y1, x2, y2 = self.box
            if x1 <= x < x2 and y1 <= y < y2:
                if asleep:
                    self.me.feel("surprised", "I wasn't sleeping! I was compiling.", 3, now)
                else:
                    self.me.pet(now)
            else:
                self.me.feel("left" if x < x1 else "right" if x >= x2 else "up" if y < y1 else "down", "What's over there?", 2, now)
            return True
        key = what.lower()[:1] if kind == "text" else ""
        if asleep and key != "z":
            self.me.feel("surprised", "I wasn't sleeping! I was compiling.", 3, now)
        elif key == "p":
            self.me.pet(now)
        elif key == "s":
            self.star = self.star or now + 1.2
        elif key == "d":
            self.dance = now + 4
            self.me._last = now
        elif key == "t":
            self.me.feel("wink", self.news, 7, now)
        elif key == "z":
            self.nap, self.dance, self.me._until = now, 0.0, 0.0
        return True

    def show(self, screen: Screen, keys: Keys) -> None:
        with FullScreen(screen) as full:
            while True:
                full.draw(self.draw(screen.size, time.time()))
                for event in keys.events(0.08):
                    if not self.handle(event, time.time()):
                        return


def greet(screen: Screen, frame) -> str:
    """Wake up in the welcome: about a second, and any key skips it. Returns what was typed meanwhile."""
    with screen, Keys() as keys:
        for face, wait in (("sleep", 0.45), ("blink", 0.12), ("open", 0.2), ("left", 0.18), ("right", 0.18), ("happy", 0.4)):
            screen.update(live=frame(face))
            typed = keys.read(wait)
            if typed:
                return typed
    return ""
