"""Putting a new effect on a recording."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QColor

from ...design import tokens
from ...shapes import Blur
from .. import speed
from ..trim import TrimState
from .kinds import kind_of

# Of the clip, the most a new effect covers.
_MOST_OF_CLIP = 0.3
# Of the picture, how much a new hide is over.
_HIDE_SHARE = (0.34, 0.14)


def new_span(trim: TrimState, kind_id: str, at: float, *, centred: bool) -> tuple[float, float]:
    """Where a new one goes: from `at`, or round it, inside what the trim
    keeps and no longer than its share of the clip."""
    length = min(kind_of(kind_id).length, trim.duration * _MOST_OF_CLIP, trim.end - trim.start)
    start = at - length / 2 if centred else at
    start = max(trim.start, min(start, trim.end - length))
    return start, start + length


def add_trim(trim: TrimState, kind_id: str, span: tuple[float, float]) -> int | None:
    """A cut or a change of speed. Its number in the trim, or None where a
    cut would have left nothing."""
    start, end = span
    if kind_id == "cut":
        if not trim.cut_out(start, end):
            return None
        return next(i for i, (a, b) in enumerate(trim.cuts) if a <= start < b)
    times = speed.TIMES[0] if kind_id == "speed" else speed.SLOW
    trim.stretches = speed.with_stretch(trim.stretches, start, end, times)
    return next(i for i, each in enumerate(trim.stretches) if each.start == start)


def hide_box(kept: QRect, span: tuple[float, float]) -> Blur:
    """A blur over the middle of what is kept, to be dragged to what it is
    to hide."""
    rect = QRectF(0, 0, kept.width() * _HIDE_SHARE[0], kept.height() * _HIDE_SHARE[1])
    rect.moveCenter(QPointF(kept.center()))
    return Blur(
        colour=QColor("#000000"), stroke_width=tokens.Metric.STROKE_DEFAULT,
        start=rect.topLeft(), end=rect.bottomRight(),
        strength=tokens.Metric.BLUR_MAX, span=span,
    )
