"""Small terminal toolkit: styled lines, a live block that repaints in place, and single-key input.

Only the standard library, plain ANSI codes and the terminal's own 16 colours, so it follows the
user's theme. Everything above the live block is ordinary output and stays in the scrollback.
"""

from __future__ import annotations

import codecs
import os
import re
import shutil
import sys
import textwrap
import time
import unicodedata

CODES = {"bold": 1, "dim": 2, "reverse": 7, "red": 31, "green": 32, "yellow": 33, "blue": 34,
         "magenta": 35, "cyan": 36}
_ESCAPES = re.compile(r"\x1b(\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(\x07|\x1b\\)?|[@-Z\\-_])")

Line = list  # of (text, "style style") pairs


def clean(text: str) -> str:
    """Text from an agent on one line, without control codes: it must not be able to drive the terminal."""
    text = " ".join(_ESCAPES.sub("", str(text)).split())
    return "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf"))


def _char_width(c: str) -> int:
    if unicodedata.combining(c) or unicodedata.category(c) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(c) in "WF" else 1


def width_of(text: str) -> int:
    return sum(map(_char_width, text))


def clip(text: str, width: int) -> str:
    if width_of(text) <= width:
        return text
    out, used = "", 0
    for c in text:
        used += _char_width(c)
        if used > width - 1:
            break
        out += c
    return out + "…" if width > 0 else ""


def pad(text: str, width: int) -> str:
    text = clip(text, width)
    return text + " " * (width - width_of(text))


def wrap(text: str, width: int, most: int = 4) -> list[str]:
    lines = textwrap.wrap(clean(text), max(10, width))
    return lines if len(lines) <= most else lines[:most - 1] + [clip(lines[most - 1] + " …", width)]


def plain(line: Line) -> str:
    return "".join(text for text, _ in line)


def paint(line: Line, width: int, color: bool = True) -> str:
    """One line as a string, cut to fit so it never wraps."""
    out, left = "", width
    for text, style in line:
        if left <= 0:
            break
        text = clip(text, left)
        left -= width_of(text)
        codes = ";".join(str(CODES[s]) for s in style.split())
        out += f"\x1b[{codes}m{text}\x1b[0m" if color and codes else text
    return out


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get("TERM") != "dumb"


class Screen:
    """Prints lines for good, and keeps a live block underneath them that is redrawn in place."""

    def __init__(self, out=None):
        self.out = out or sys.stdout
        self.color = "NO_COLOR" not in os.environ
        self._live: list[Line] = []
        self._size = (0, 0)
        if os.name == "nt":
            os.system("")  # switches ANSI codes on in the Windows console

    @property
    def size(self) -> tuple[int, int]:
        size = shutil.get_terminal_size((100, 30))
        return max(20, size.columns), max(6, size.lines)

    def __enter__(self):
        self.out.write("\x1b[?25l")
        return self

    def __exit__(self, *exc):
        self.update(live=[])
        self.out.write("\x1b[?25h")
        self.out.flush()

    def update(self, lines: list[Line] = (), live: list[Line] | None = None) -> None:
        """Print `lines` above the live block and redraw the block, in one write so it doesn't flicker."""
        width, height = self.size
        live = (self._live if live is None else live)[-(height - 1):]
        if not lines and live == self._live and (width, height) == self._size:
            return
        # after the window got narrower, lines drawn earlier take up more rows
        rows = sum(max(1, -(-min(width_of(plain(l)), self._size[0] - 1) // width)) for l in self._live)
        text = "\x1b[?2026h" + (f"\r\x1b[{rows}A" if rows else "\r") + "\x1b[J"
        text += "".join(paint(l, width - 1, self.color) + "\n" for l in [*lines, *live])
        self.out.write(text + "\x1b[?2026l")
        self.out.flush()
        self._live, self._size = live, (width, height)


class Keys:
    """Reads keys as they are pressed. Ctrl+C arrives as a key, so running checks aren't hit by it."""

    def __enter__(self):
        self._decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        self._old = None
        if os.name != "nt" and sys.stdin.isatty():
            import termios
            self._fd = sys.stdin.fileno()
            self._old = termios.tcgetattr(self._fd)
            new = termios.tcgetattr(self._fd)
            new[3] &= ~(termios.ICANON | termios.ECHO | termios.ISIG)
            termios.tcsetattr(self._fd, termios.TCSADRAIN, new)
        return self

    def __exit__(self, *exc):
        if self._old:
            import termios
            termios.tcsetattr(self._fd, termios.TCSADRAIN, self._old)

    def read(self, wait: float) -> str:
        """What was typed within `wait` seconds, without arrow keys and the like."""
        if os.name == "nt":
            import msvcrt
            end, text = time.time() + wait, ""
            while time.time() < end and not text:
                while msvcrt.kbhit():
                    c = msvcrt.getwch()
                    if c in "\x00\xe0":
                        msvcrt.getwch()  # second half of an arrow or function key
                    else:
                        text += "\x7f" if c == "\b" else c
                time.sleep(0.02)
            return text
        if not self._old:
            time.sleep(wait)
            return ""
        import select
        if not select.select([self._fd], [], [], wait)[0]:
            return ""
        data = os.read(self._fd, 4096)
        if not data:  # the terminal is gone
            return "\x03"
        return _ESCAPES.sub("", re.sub(r"\x1bO.", "", self._decode(data)))


class Field:
    """A one-line text field."""

    def __init__(self):
        self.text = ""

    def feed(self, keys: str) -> list[str]:
        """Take typed keys; returns the lines finished with Enter."""
        done = []
        for c in keys:
            if c in "\r\n":
                done.append(self.text.strip())
                self.text = ""
            elif c in "\x7f\b":
                self.text = self.text[:-1]
            elif c in "\x15\x1b":  # Ctrl+U or Esc
                self.text = ""
            elif c == "\x17":  # Ctrl+W
                self.text = self.text.rstrip().rpartition(" ")[0]
                self.text += " " if self.text else ""
            elif c == "\t" or c.isprintable():
                self.text += " " if c == "\t" else c
        return done

    def line(self, hint: str, width: int) -> Line:
        if not self.text:
            return [("  › ", "bold"), (hint[:1], "reverse"), (hint[1:], "dim")]
        text = self.text
        while width_of(text) > max(8, width - 8):  # keep the end, where the typing happens, in view
            text = text[1:]
        return [("  › ", "bold"), (text, ""), (" ", "reverse")]
