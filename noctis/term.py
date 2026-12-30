"""Small terminal toolkit: styled lines, a live block that repaints in place, and single-key input.

Only the standard library and plain ANSI codes. Text and states use the terminal's own colours, so they
follow the user's theme; each agent has a colour of its own where the terminal has 256 of them. Everything above the live block is ordinary output and stays in the scrollback.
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
# the same colours the agents wear in the 3D office: (of 256, of 16)
AGENTS = {"claude": (173, 31), "codex": (36, 32), "gemini": (69, 34), "aider": (107, 32), "opencode": (178, 33),
          "manager": (141, 35), "fake-coder": (36, 32), "fake-writer": (173, 31), "fake-checker": (69, 34)}
_MANY = "256" in os.environ.get("TERM", "") or bool(os.environ.get("COLORTERM") or os.environ.get("WT_SESSION"))


_TRUE = os.environ.get("COLORTERM") in ("truecolor", "24bit") or bool(os.environ.get("WT_SESSION"))


def _code(style: str) -> str:
    if style[0] in "#_":  # "#rrggbb" for the letters, "_rrggbb" for what is behind them
        r, g, b = (int(style[i:i + 2], 16) for i in (1, 3, 5))
        layer = 38 if style[0] == "#" else 48
        if _TRUE:
            return f"{layer};2;{r};{g};{b}"
        return f"{layer};5;{16 + 36 * round(r / 51) + 6 * round(g / 51) + round(b / 51)}" if _MANY else ""
    if style.startswith("@"):
        many, few = AGENTS.get(style[1:], (175, 35))
        return f"38;5;{many}" if _MANY else str(few)
    return str(CODES[style])


def pixels(rows: list[str], colors: dict[str, str]) -> list[Line]:
    """A small picture, two pixels to a character. `colors` gives "rrggbb" for each letter; others are see-through."""
    out = []
    for up, low in zip(rows[::2], rows[1::2]):
        line = []
        for a, b in zip(up, low):
            a, b = colors.get(a), colors.get(b)
            line.append((" ", "") if not (a or b) else ("▀", f"#{a} _{b}") if a and b and a != b else ("█", f"#{a}") if a and b else
                        ("▀", f"#{a}") if a else ("▄", f"#{b}"))
        out.append(line)
    return out


def agent(name: str) -> str:
    """The style of an agent's name."""
    return "@" + "".join(c for c in name if c.isalnum() or c in "-_")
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
        codes = ";".join(filter(None, map(_code, style.split())))
        out += f"\x1b[{codes}m{text}\x1b[0m" if color and codes else text
    return out


def fill(line: Line, width: int) -> Line:
    """The line cut or padded to exactly `width`."""
    out, left = [], width
    for text, style in line:
        text = clip(text, left)
        left -= width_of(text)
        out.append((text, style))
        if left <= 0:
            break
    return out + [(" " * left, "")]


def frame(lines: list[Line], width: int, title: Line = (), style: str = "dim") -> list[Line]:
    """A rounded frame around `lines`, with a title in its top edge."""
    inner, head = width - 6, [(" ", ""), *title, (" ", "")] if title else []
    head = fill(head, min(sum(width_of(t) for t, _ in head), inner)) if head else []
    rest = width - 5 - sum(width_of(t) for t, _ in head)
    return [[("  ╭─", style), *head, ("─" * rest + "╮", style)],
            *[[("  │ ", style), *fill(l, inner), (" │", style)] for l in lines],
            [("  ╰" + "─" * (width - 4) + "╯", style)]]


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


class FullScreen:
    """Takes over the window and gives it back as it was. The mouse is only listened to in here,
    so scrolling and selecting text work as usual everywhere else."""

    def __init__(self, screen: Screen):
        self.screen, self._drawn = screen, None

    def __enter__(self):
        self.screen.out.write("\x1b[?1049h\x1b[?25l\x1b[?1000h\x1b[?1006h")
        return self

    def __exit__(self, *exc):
        self.screen.out.write("\x1b[?1006l\x1b[?1000l\x1b[?1049l")
        self.screen.out.flush()

    def draw(self, lines: list[Line]) -> None:
        width, height = self.screen.size
        rows = [paint(l, width, self.screen.color) for l in lines[:height]]
        if (rows, width, height) != self._drawn:
            self._drawn = (rows, width, height)
            self.screen.out.write("\x1b[?2026h\x1b[H" + "\n".join(r + "\x1b[K" for r in rows) + "\x1b[J\x1b[?2026l")
            self.screen.out.flush()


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

    def read(self, wait: float, raw: bool = False) -> str:
        """What was typed within `wait` seconds, without arrow keys and the like."""
        if os.name == "nt":
            import msvcrt
            end, text = time.time() + wait, ""
            while time.time() < end and not text:
                while msvcrt.kbhit():
                    c = msvcrt.getwch()
                    if c in "\x00\xe0":
                        second = msvcrt.getwch()  # an arrow or function key comes in two halves
                        if raw:
                            text += {"H": "\x1b[A", "P": "\x1b[B", "M": "\x1b[C", "K": "\x1b[D"}.get(second, "")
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
        return data.decode("latin-1") if raw else _ESCAPES.sub("", re.sub(r"\x1bO.", "", self._decode(data)))

    def events(self, wait: float) -> list[tuple]:
        """Keys and mouse: ("text", "a"), ("key", "up"), ("click", column, row) and ("wheel", 1, column, row)."""
        got = self.read(wait, raw=True)
        out: list[tuple] = []
        for m in re.finditer(r"\x1b\[<(\d+);(\d+);(\d+)([Mm])|\x1b[\[O]([A-Z])|\x1b\[(\d+)~|\x1b\[[0-?]*[ -/]*[@-~]|([\x1b\r\n\t\x03\x7f\b])|([^\x00-\x1f\x7f]+)", got):
            if m[1]:
                button, x, y = int(m[1]), int(m[2]) - 1, int(m[3]) - 1
                if button in (64, 65):
                    out.append(("wheel", 1 if button == 65 else -1, x, y))
                elif button == 0 and m[4] == "M":
                    out.append(("click", x, y))
            elif m[5] or m[6]:
                name = {"A": "up", "B": "down", "C": "right", "D": "left", "H": "home", "F": "end", "Z": "backtab"}.get(m[5]) or {"5": "pageup", "6": "pagedown"}.get(m[6])
                if name:
                    out.append(("key", name))
            elif m[7]:
                out.append(("key", {"\x1b": "esc", "\r": "enter", "\n": "enter", "\t": "tab", "\x03": "stop"}.get(m[7], "erase")))
            elif m[8]:
                text = m[8] if os.name == "nt" else self._decode(m[8].encode("latin-1"))
                if text:
                    out.append(("text", text))
        return out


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
            return [("› ", "bold"), (hint[:1], "reverse"), (hint[1:], "dim")]
        text = self.text
        while width_of(text) > max(8, width - 3):  # keep the end, where the typing happens, in view
            text = text[1:]
        return [("› ", "bold"), (text, ""), (" ", "reverse")]
