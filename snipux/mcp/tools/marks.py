"""Marks as a model writes them, made into the `snipux.shapes` the editor draws.

Every position and length here is in the picture's own pixels: a mark is
drawn on the file, never on a screen, so `length_scale` stays 1.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor

from snipux.design import tokens
from snipux.marks import TEXT_FONTS, TEXT_SIZE_DEFAULT, TEXT_SIZE_RANGE
from snipux.shapes import (
    Arrow, Blur, Callout, Ellipse, Highlighter, Line, Pixelate, Rectangle, Redact, Shape,
    Spotlight, StepMarker, Text,
)

from ..toolbox import ToolError
from . import arguments as read

# Snipux's Red swatch: it shows on light and dark screens alike, which the
# editor's own first colour, a near-white yellow, does not.
DEFAULT_COLOUR = "#ef4444"
# The highlighter's own yellow, as in the editor.
HIGHLIGHT_COLOUR = tokens.DEFAULT_INK
FILLS = tuple(name for name, _label in tokens.FILL_CYCLE)
DASHES = tuple(name for name, _pattern, _label in tokens.DASH_CYCLE)
STRENGTH = tokens.STRENGTH_RANGE


def build_marks(raw: object) -> list[Shape]:
    if not isinstance(raw, list) or not raw:
        raise ToolError("'marks' must be a list of at least one mark.")
    shapes, steps = [], 0
    for index, mark in enumerate(raw, start=1):
        if not isinstance(mark, dict):
            raise ToolError(f"Mark {index} must be an object.")
        kind = mark.get("type")
        build = _BUILDERS.get(kind)
        if build is None:
            raise ToolError(
                f"Mark {index} has type {kind!r}; it must be one of {', '.join(_BUILDERS)}."
            )
        if kind == "step":
            steps += 1
            mark = {"number": steps, **mark}
        try:
            shapes.append(build(mark))
        except ToolError as exc:
            raise ToolError(f"Mark {index} ({kind}): {exc}") from exc
    return shapes


def _colour(mark: dict, default: str = DEFAULT_COLOUR) -> QColor:
    value = mark.get("color", default)
    colour = QColor(value) if isinstance(value, str) else QColor()
    if not colour.isValid():
        raise ToolError(f"'color' must be a colour such as '#ef4444' or 'red', not {value!r}.")
    return colour


def _ink(mark: dict, default: str = DEFAULT_COLOUR) -> dict:
    """What every mark has: its colour and its line thickness. Not `width`,
    which is a box's."""
    thickness = read.number(mark, "thickness", tokens.Metric.STROKE_DEFAULT)
    if thickness <= 0:
        raise ToolError("'thickness' must be above 0.")
    return {"colour": _colour(mark, default), "stroke_width": thickness}


def _ends(mark: dict) -> dict:
    return {"start": read.point(mark.get("from"), "from"), "end": read.point(mark.get("to"), "to")}


def _corners(mark: dict) -> dict:
    box = read.rect(mark, "it")
    return {"start": box.topLeft(), "end": box.bottomRight()}


def _at(mark: dict) -> dict:
    x, y = read.number(mark, "x"), read.number(mark, "y")
    if x is None or y is None:
        raise ToolError("it needs 'x' and 'y'.")
    return {"point": read.point([x, y], "x, y")}


def _arrow(mark: dict) -> Shape:
    return Arrow(
        **_ink(mark), **_ends(mark), dash=read.choice(mark, "dash", "solid", DASHES),
        both=read.flag(mark, "both_ends", False),
    )


def _line(mark: dict) -> Shape:
    return Line(**_ink(mark), **_ends(mark), dash=read.choice(mark, "dash", "solid", DASHES))


def _box(kind: type) -> Callable[[dict], Shape]:
    def build(mark: dict) -> Shape:
        return kind(
            **_ink(mark), **_corners(mark),
            fill=read.choice(mark, "fill", "outline", FILLS),
            dash=read.choice(mark, "dash", "solid", DASHES),
        )

    return build


def _text(mark: dict) -> Shape:
    low, high = TEXT_SIZE_RANGE
    return Text(
        **_ink(mark), **_at(mark), text=_words(mark),
        text_size=read.whole_number(mark, "size", TEXT_SIZE_DEFAULT, low, high),
        font=read.choice(mark, "font", TEXT_FONTS[0], TEXT_FONTS),
        bold=read.flag(mark, "bold", True), box=read.flag(mark, "box", True),
    )


def _callout(mark: dict) -> Shape:
    ink = _ink(mark)
    size = read.number(mark, "size")
    if size is not None:
        # A callout's type is sized from its width, three to one, as in the editor.
        ink["stroke_width"] = max(size, 1.0) / Callout.TEXT_FONT_SIZE_FACTOR
    return Callout(**ink, **_ends(mark), text=_words(mark))


def _words(mark: dict) -> str:
    words = read.text(mark, "text")
    if not words:
        raise ToolError("it needs 'text'.")
    return words


def _highlight(mark: dict) -> Shape:
    return Highlighter(**_ink(mark, HIGHLIGHT_COLOUR), bands=[QRectF(read.rect(mark, "it"))])


def _obscuring(kind: type) -> Callable[[dict], Shape]:
    def build(mark: dict) -> Shape:
        strength = read.whole_number(mark, "strength", tokens.Metric.BLUR_DEFAULT, *STRENGTH)
        return kind(**_ink(mark), **_corners(mark), strength=strength)

    return build


def _spotlight(mark: dict) -> Shape:
    dim = read.number(mark, "dim")
    if dim is not None and not 0 <= dim <= 1:
        raise ToolError("'dim' must be from 0 to 1.")
    return Spotlight(**_ink(mark), **_corners(mark), dim=dim)


def _step(mark: dict) -> Shape:
    diameter = read.number(mark, "size", tokens.Metric.STEP_D)
    if diameter <= 0:
        raise ToolError("'size' must be above 0.")
    return StepMarker(
        **_ink(mark), **_at(mark), number=read.whole_number(mark, "number", 1, 0, 999),
        diameter=diameter,
    )


_BUILDERS: dict[str, Callable[[dict], Shape]] = {
    "arrow": _arrow,
    "line": _line,
    "rectangle": _box(Rectangle),
    "ellipse": _box(Ellipse),
    "text": _text,
    "callout": _callout,
    "highlight": _highlight,
    "blur": _obscuring(Blur),
    "pixelate": _obscuring(Pixelate),
    "redact": _obscuring(Redact),
    "spotlight": _spotlight,
    "step": _step,
}

MARK_TYPES = tuple(_BUILDERS)
