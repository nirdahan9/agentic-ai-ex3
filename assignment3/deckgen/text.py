"""Mixed Hebrew/English text, and an estimate of how much room a text needs.

In a right-to-left paragraph, neutral characters at the edge of an English token are drawn on the wrong
side: `search_catalog()` shows its parentheses before the name. Direction marks around such tokens fix it.
"""

import json
import re
from pathlib import Path

LRM, RLM = "\u200e", "\u200f"
_MARKS = str.maketrans("", "", LRM + RLM)
HEBREW = re.compile(r"[\u05d0-\u05ea]")

# `code` in backticks, or a bare identifier: with an underscore, or with a neutral character at its edge
_SPAN = re.compile(
    r"`([^`]+)`"
    r"|(?<![A-Za-z0-9])("
    r"https?://[^\s,;]+"
    r"|[@./_]+[A-Za-z][A-Za-z0-9_./-]*(?:\(\))?"  # @tool, /skills/, .env, __start__
    r"|[A-Za-z][A-Za-z0-9_.]*(?:\(\)|_(?![A-Za-z0-9_]))"  # search_catalog()
    r"|[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+(?:[-.][A-Za-z0-9]+)*"  # create_agent, outline_v1.json
    r")"
)

# The wider of Assistant and Arial for every character: the text also fits where Assistant is replaced
_WIDTHS = json.loads((Path(__file__).parent / "font_widths.json").read_text(encoding="utf-8"))
MONO_WIDTH = 0.6002  # Courier New and Liberation Mono advance width, in em
LINE_HEIGHT = 1.2  # of the font size; set on every paragraph and confirmed in a rendered PDF (tests/test_render.py)
SAFETY = 1.03


def spans(text: str) -> list[tuple[str, bool]]:
    """Split Hebrew text into (text, is_code) spans, with direction marks around the code spans."""
    result, position = [], 0
    rtl = HEBREW.search(text) or text.startswith(RLM)
    outer = RLM if rtl else ""  # in an English-only text the whole line reads left to right
    for match in _SPAN.finditer(text):
        if match.start() > position:
            result.append((text[position : match.start()].replace("`", ""), False))
        token = match.group(1) or match.group(2)
        tail = "." if match.group(2) and token.endswith(".") else ""  # a sentence-ending period is not code
        result.append((outer + LRM + (token[:-1] if tail else token) + LRM + outer, True))
        if tail:
            result.append((tail, False))
        position = match.end()
    if position < len(text):
        result.append((text[position:].replace("`", ""), False))
    return result if outer else [(LRM + piece + LRM, is_code) for piece, is_code in result]


def plain(text: str) -> str:
    """The visible characters only: no direction marks and no backticks."""
    return text.translate(_MARKS).replace("`", "")


def width_em(text: str, bold: bool = False, mono: bool = False) -> float:
    text = text.translate(_MARKS)
    if mono:
        return len(text) * MONO_WIDTH
    table = _WIDTHS["bold" if bold else "regular"]
    return sum(table.get(char, 750) for char in text) / 1000


def _wrap(pieces: list[tuple[str, float]], available: float) -> int:
    """Lines needed by greedy wrapping. `pieces` are words (with their trailing space) and their widths."""
    lines, used = 1, 0.0
    for word, width in pieces:
        visible = width if not word.endswith(" ") else width * len(word.rstrip()) / len(word)
        if used and used + visible > available:
            lines, used = lines + 1, 0.0
        while width > available:  # a single word longer than the line is broken by the renderer
            lines, width = lines + 1, width - available
        used += width
    return lines


def lines_needed(runs: list[tuple[str, float, bool, bool]], available_pt: float) -> int:
    """Lines of one paragraph. Each run is (text, size_pt, bold, mono)."""
    pieces: list[tuple[str, float]] = []
    glue = False
    for text, size, bold, mono in runs:
        for word in re.findall(r"\S+\s*|\s+", text.translate(_MARKS)):
            width = width_em(word, bold, mono) * size * SAFETY
            if glue and pieces:  # a run boundary inside a word is not a line-break opportunity
                previous, previous_width = pieces.pop()
                word, width = previous + word, previous_width + width
            pieces.append((word, width))
            glue = not word[-1].isspace()
    return _wrap(pieces, available_pt)
