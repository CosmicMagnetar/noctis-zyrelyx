"""The Noctis logo for the terminal: a robot with a crescent moon for a smile, and the name."""

from __future__ import annotations

from .term import Line, pixels

FACE = ["..aaaaaaaa..",
        ".aaaaaaaaaa.",
        "aavvvvvvvvaa",
        "aavwvvvvwvaa",
        "bbvwvvvvwvbb",
        "bbvvvvvvvvbb",
        "bbvyvvvvyvbb",
        "ccvvyyyyvvcc",
        ".cccccccccc.",
        "..cccccccc.."]
LETTERS = {"N": ["X...X", "XX..X", "X.X.X", "X..XX", "X...X", "X...X"], "O": [".XXX.", "X...X", "X...X", "X...X", "X...X", ".XXX."],
           "C": [".XXXX", "X....", "X....", "X....", "X....", ".XXXX"], "T": ["XXXXX", "..X..", "..X..", "..X..", "..X..", "..X.."],
           "I": ["XXX", ".X.", ".X.", ".X.", ".X.", "XXX"], "S": [".XXXX", "X....", ".XXX.", "....X", "....X", "XXXX."]}
COLORS = {"a": "ffd890", "b": "ffc76b", "c": "f0a94a", "v": "1c2839", "w": "ffffff", "y": "ffc76b",
          "1": "ffdf9f", "2": "ffcf80", "3": "ffbd66", "4": "f7a46a", "5": "dd8c8f", "6": "b48be0"}


def face() -> list[Line]:
    return pixels(FACE, COLORS)


def name() -> list[Line]:
    rows = [" ".join(LETTERS[c][y].replace("X", str(i + 1)) for i, c in enumerate("NOCTIS")) for y in range(6)]
    return pixels(rows, COLORS)


def banner(*under: Line) -> list[Line]:
    """The face with the name beside it, and up to two lines under the name."""
    right = [*name(), *under, [], []]
    return [[*f, ("   ", ""), *r] for f, r in zip(face(), right)]
