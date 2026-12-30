"""The Noctis logo for the terminal: the moon-headed robot, and the name."""

from __future__ import annotations

from .companion import picture
from .term import Line, pixels

LETTERS = {"N": ["X...X", "XX..X", "X.X.X", "X..XX", "X...X", "X...X"], "O": [".XXX.", "X...X", "X...X", "X...X", "X...X", ".XXX."],
           "C": [".XXXX", "X....", "X....", "X....", "X....", ".XXXX"], "T": ["XXXXX", "..X..", "..X..", "..X..", "..X..", "..X.."],
           "I": ["XXX", ".X.", ".X.", ".X.", ".X.", "XXX"], "S": [".XXXX", "X....", ".XXX.", "....X", "....X", "XXXX."]}
COLORS = {"1": "ffdf9f", "2": "ffcf80", "3": "ffbd66", "4": "f7a46a", "5": "dd8c8f", "6": "b48be0"}


def name() -> list[Line]:
    rows = [" ".join(LETTERS[c][y].replace("X", str(i + 1)) for i, c in enumerate("NOCTIS")) for y in range(6)]
    return pixels(rows, COLORS)


def banner(*under: Line, face: str = "happy") -> list[Line]:
    """The head with the name beside it, and up to two lines under the name."""
    head = picture(face)
    right = [[], *name(), [], *under, [], []]
    return [[*h, ("   ", ""), *r] for h, r in zip(head, right)]
