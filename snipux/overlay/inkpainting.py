"""What the ink looks like over the frozen frame.

The images are built and cached by `inklayers.InkLayers`, which holds the
reasoning for each; this hands it the window's frame, marks and size.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QImage, QPainter

from snipux.overlay.inklayers import covered_mark_count
from snipux.overlay.part import OverlayPart
from snipux.shapes import Crop, ObscuringShape, Shape


class InkPainter(OverlayPart):
    def base_layer(self) -> QImage:
        """Layer 1's own pixels: the frame with every committed obscuring
        mark baked in. Never reads the selection, so an obscured patch stays
        over the pixels it was drawn on across a re-frame.
        """
        window = self.window
        marks = () if window.ink.hidden else window.ink.marks
        return window.ink.layers.base_layer_image(
            window.desk.frame, marks, window.desk.frame_scale(window.rect())
        )

    def paint(self, painter: QPainter) -> None:
        """The marks, clipped to the selection: one outside it stays in the
        store, and reappears the instant the selection grows back over it.

        Nothing is renumbered here. A step's number is assigned once, when
        it is made; a repaint that wrote numbers by list order wrote them
        into the marks, and the export came out renumbered.
        """
        ink = self.window.ink
        if ink.hidden:
            return
        if not ink.marks and ink.in_progress is None and ink.pending_callout is None:
            return
        painter.save()
        painter.setClipRect(QRectF(self.window.selection.rect))
        self._paint_committed(painter)
        if ink.pending_callout is not None:
            # With the words typed so far: the field they are typed into
            # shows nothing of its own.
            ink.text_editor.paint_callout(painter, ink.pending_callout)
        if ink.in_progress is not None:
            _paint_in_progress(painter, ink.in_progress)
        painter.restore()

    def _paint_committed(self, painter: QPainter) -> None:
        window, ink = self.window, self.window.ink
        # Not the label being typed again: its field is where it is.
        marks = tuple(mark for mark in ink.marks if mark is not ink.retyped)
        covered = covered_mark_count(marks)
        if covered:
            # Ink an obscuring mark was drawn over, already flattened in
            # order with it.
            painter.drawImage(
                QRectF(window.rect()),
                ink.layers.covered_ink_image(window.desk.frame, marks, covered),
            )
        # Obscuring marks are not in this layer: they are in `base_layer`.
        drawn = ink.layers.ink_layer_image(
            marks, covered, window.width(), window.height(), window.devicePixelRatioF()
        )
        if drawn is not None:
            painter.drawImage(QPointF(0, 0), drawn)


def _paint_in_progress(painter: QPainter, shape: Shape) -> None:
    """The stroke being drawn. An obscuring one borrows the crop's marquee:
    its real effect is expensive and depends on what is drawn before it."""
    if isinstance(shape, ObscuringShape):
        Crop(
            colour=shape.colour,
            stroke_width=shape.stroke_width,
            start=shape.start,
            end=shape.end,
        ).draw(painter)
        return
    shape.draw(painter)
