"""A canvas's marks, painted: the document with the obscuring ones baked in,
and the rest live over it."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPen

from .. import shapes
from ..design import tokens

if TYPE_CHECKING:
    from .canvas import InkCanvas


class Ink:
    def __init__(self, canvas: InkCanvas):
        self._canvas = canvas
        self._key: tuple | None = None
        self._composite: QImage | None = None

    def drop(self) -> None:
        self._key = self._composite = None

    def _marks(self) -> list[shapes.Shape]:
        """The marks to paint, bottom first, as they are at this moment of
        whatever is being done to one."""
        canvas, shown = self._canvas, []
        for mark in canvas.store.marks:
            if mark is canvas.selected and canvas.selection.dragged is not None:
                mark = canvas.selection.dragged
            if mark is canvas.labels.retyped:
                # Its words are in the field over it.
                if isinstance(mark, shapes.Text):
                    continue
                mark = replace(mark, text="")
            if canvas.showing(mark):
                shown.append(mark)
        return shown

    @staticmethod
    def _baked(marks: list[shapes.Shape]) -> int:
        """How many of `marks`, from the first, `composited` holds."""
        return max(
            (
                index for index, shape in enumerate(marks, 1)
                if isinstance(shape, shapes.ObscuringShape)
            ),
            default=0,
        )

    def composited(self) -> QImage:
        """The document with every mark up to the last obscuring one baked
        in, in the order the saved file has them: a blur covers the ink that
        was under it when it was drawn, and not what was drawn on it since.

        Cached against those marks and the document itself: a repaint
        triggered by anything else -- an in-progress stroke, a resize, a
        zoom -- must not redo the sampling every frame.
        """
        base = self._canvas.document()
        marks = self._marks()
        marks = marks[: self._baked(marks)]
        if not marks:
            return base
        key = (base.cacheKey(), marks)
        if key != self._key:
            self._key, self._composite = key, shapes.render(base, marks)
        return self._composite

    def paint(self, painter: QPainter) -> None:
        canvas = self._canvas
        rect = canvas.document_rect()
        painter.drawImage(rect, self.composited())

        # What was drawn since the last obscuring mark is painted live,
        # through the same transform: Blur and Pixelate sample pixels that
        # are already there and raise from draw(), so they are in the base.
        painter.save()
        painter.translate(rect.topLeft())
        painter.scale(canvas.scale(), canvas.scale())
        marks = self._marks()
        for shape in marks[self._baked(marks):]:
            shape.draw(painter)
        if canvas.labels.pending_callout is not None:
            # Its body, under the field being typed into.
            canvas.labels.pending_callout.draw(painter)
        if canvas.drawing.stroke is not None:
            self._paint_stroke(painter, canvas.drawing.stroke)
        painter.restore()

    @staticmethod
    def _paint_stroke(painter: QPainter, stroke: shapes.Shape) -> None:
        if not isinstance(stroke, shapes.ObscuringShape):
            stroke.draw(painter)
            return
        # An in-progress obscuring mark cannot be previewed by sampling on
        # every mouse-move without stalling, so its region is outlined until
        # it commits -- better than the nothing-at-all that read as the tool
        # being broken.
        pen = QPen(QColor(tokens.Color.ACCENT))
        pen.setStyle(Qt.PenStyle.DashLine)
        pen.setWidth(2)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(stroke.start, stroke.end).normalized())
