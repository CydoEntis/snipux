"""The effects row: one pill for each, and which of them a press is on."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from ...i18n import tr
from ...winchrome import ui_font
from ..effects.kinds import kind_of
from ..effects.model import Segment
from . import metrics as m
from .layout import RailLayout

_MIDDLE = Qt.AlignmentFlag.AlignVCenter


class EffectsRow:
    def __init__(self, layout: RailLayout):
        self._layout = layout
        self.segments: list[Segment] = []
        self.selected: Segment | None = None
        # An effect being dragged over from the shelf: its kind and span.
        self.drop: tuple[str, float, float] | None = None
        self.shelf_open = False

    def rect(self, segment: Segment) -> QRectF:
        rect = self._layout.span_rect(segment.start, segment.end, m.EFFECTS)
        # Never so thin that there is no taking hold of it.
        rect.setWidth(max(8.0, rect.width()))
        return rect

    def at(self, pos: QPointF) -> tuple[Segment, str] | None:
        """The effect a press at `pos` is on, and which part of it: "in",
        "out" or "move"."""
        # The selected one first, then the last drawn, which is on top.
        ordered = sorted(reversed(self.segments), key=lambda s: s != self.selected)
        for segment in ordered:
            rect = self.rect(segment)
            if not rect.adjusted(-3, 0, 3, 0).contains(pos):
                continue
            grab = min(m.SEGMENT_GRAB, rect.width() / 3)
            if pos.x() <= rect.left() + grab:
                return segment, "in"
            if pos.x() >= rect.right() - grab:
                return segment, "out"
            return segment, "move"
        return None

    # -- paint -----------------------------------------------------------

    def paint(self, painter: QPainter) -> None:
        if not self.segments and self.drop is None:
            self._paint_hint(painter)
        for segment in sorted(self.segments, key=lambda s: s == self.selected):
            _pill(painter, self.rect(segment), segment.kind, segment.label,
                  selected=segment == self.selected)
        if self.drop is not None:
            kind, start, end = self.drop
            rect = self._layout.span_rect(start, end, m.EFFECTS)
            _pill(painter, rect, kind, kind_of(kind).label, selected=False, dashed=True)

    @property
    def hint(self) -> str:
        """What the row says while it is empty."""
        if self.shelf_open:
            return tr("Drag an effect from the shelf onto this row, or click one to add it "
                      "at the playhead")
        return tr("No effects yet. Press + or Effects to add cuts, speed, zoom or blur")

    def _paint_hint(self, painter: QPainter) -> None:
        painter.setFont(ui_font(11, 400))
        painter.setPen(QColor(m.EMPTY_FG))
        rect = self._layout.row(m.EFFECTS).adjusted(10, 0, -10, 0)
        text = painter.fontMetrics().elidedText(
            self.hint, Qt.TextElideMode.ElideRight, int(rect.width())
        )
        painter.drawText(rect, int(_MIDDLE | Qt.AlignmentFlag.AlignLeft), text)


def _pill(
    painter: QPainter, rect: QRectF, kind: str, label: str, *,
    selected: bool, dashed: bool = False,
) -> None:
    colour = QColor(kind_of(kind).colour)
    fill = QColor(colour)
    fill.setAlphaF(0.9 if selected else 0.22)
    painter.setBrush(fill)
    if selected:
        painter.setPen(QPen(QColor(m.PLAYHEAD), 1.5))
    elif dashed:
        painter.setPen(QPen(colour, 1, Qt.PenStyle.DashLine))
    else:
        painter.setPen(Qt.PenStyle.NoPen)
    painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
    ink = QColor(m.PLAYHEAD_FG) if selected else colour
    if selected:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 90))
        for x in (rect.left() + 3, rect.right() - 5):
            painter.drawRoundedRect(QRectF(x, rect.top() + 4, 2, rect.height() - 8), 1, 1)
    inner = rect.adjusted(8, 0, -6, 0)
    if inner.width() > 14:
        painter.setFont(ui_font(10.5, 600))
        painter.setPen(ink)
        text = painter.fontMetrics().elidedText(
            label, Qt.TextElideMode.ElideRight, int(inner.width())
        )
        painter.drawText(inner, int(_MIDDLE | Qt.AlignmentFlag.AlignLeft), text)
