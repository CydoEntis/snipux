"""Breaking a callout's words into lines that fit its body."""

from __future__ import annotations

from PySide6.QtGui import QFontMetricsF


def wrap_spans(text: str, metrics: QFontMetricsF, max_width: float) -> list[tuple[int, int]]:
    """`text` as lines no wider than `max_width` per `metrics`: each line a
    `(start, end)` slice of `text`, so a caret index can be found on them.

    Greedy word wrap: a line takes words until the next would overflow it,
    and the one space it broke at belongs to neither line. A word wider than
    a whole line is broken between letters, since the body must hold it and
    never spill. Empty text is one empty line: an empty body is a line tall.
    """
    spans: list[tuple[int, int]] = []
    start = 0
    while True:
        end = _line_end(text, start, metrics, max_width)
        spans.append((start, end))
        if end >= len(text):
            return spans
        start = end + 1 if text[end] == " " else end


def wrap_text(text: str, metrics: QFontMetricsF, max_width: float) -> list[str]:
    """`wrap_spans`, as the strings it slices out."""
    return [text[start:end] for start, end in wrap_spans(text, metrics, max_width)]


def _line_end(text: str, start: int, metrics: QFontMetricsF, max_width: float) -> int:
    """Where the line beginning at `start` ends: after its last whole word
    that fits, or, when not even its first word fits, its last letter."""
    fits = None
    for end in _word_ends(text, start):
        if metrics.horizontalAdvance(text[start:end]) > max_width:
            break
        fits = end
    if fits is not None:
        return fits
    end = start + 1
    while end < len(text) and metrics.horizontalAdvance(text[start:end + 1]) <= max_width:
        end += 1
    return end


def _word_ends(text: str, start: int):
    """Each place after `start` a line could end: before a space, or at the
    end of the text."""
    space = text.find(" ", start)
    while space != -1:
        yield space
        space = text.find(" ", space + 1)
    yield len(text)
