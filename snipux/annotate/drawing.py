"""A mark being drawn on a canvas, or rubbed out: what a press with each tool
does, and what the drag and the release after it do."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QGuiApplication

from .. import shapes
from ..marks import begin_stroke, extend_stroke, snap_to_text
from ..overlay.loupe import rgb_of

if TYPE_CHECKING:
    from .canvas import InkCanvas


class Drawing:
    def __init__(self, canvas: InkCanvas):
        self._canvas = canvas
        # The mark as it is so far.
        self.stroke: shapes.Shape | None = None
        # True for the duration of an eraser press, so a drag rubs out
        # everything it passes over rather than only what it started on.
        self._erasing = False

    def drop_stroke(self) -> None:
        self.stroke = None

    def stop_erasing(self) -> None:
        self._erasing = False

    # -- press -----------------------------------------------------------

    def press(self, tool: str, at: QPointF) -> None:
        """A press at `at`, in the canvas's own coordinates."""
        position = self._canvas.to_image(at)
        if tool == "eraser":
            # Armed for the whole press, so the eraser can be swept over a
            # group of marks instead of aimed at each one. Rubbing something
            # out is a sweep everywhere else it exists.
            self._erasing = True
            self._erase_at(position)
        elif tool == "eyedropper":
            self._pick_at(position)
        elif tool == "text":
            self._canvas.labels.begin(at, self._canvas.styles.of(tool))
        else:
            # Any other tool ends a label still being typed, rather than
            # abandoning it: a click elsewhere never blurs the field, so
            # nothing else would force the commit.
            self._canvas.labels.commit()
            if tool == "step":
                self._add_step(position)
            else:
                self._begin(tool, position)

    def _pick_at(self, position: QPointF) -> None:
        """The document's own pixel, as on the overlay: never the ink."""
        document = self._canvas.document()
        # Floored: a press just off the left edge is not its first column.
        pixel = QPoint(math.floor(position.x()), math.floor(position.y()))
        if document.rect().contains(pixel):
            colour = document.pixelColor(pixel)
            shift = QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier
            self._canvas.colourPicked.emit(rgb_of(colour) if shift else colour.name())

    def _add_step(self, position: QPointF) -> None:
        # Click only, no drag -- the same rule the overlay applies.
        style = self._canvas.styles.of("step")
        store = self._canvas.store
        step = shapes.StepMarker(
            colour=QColor(style.colour),
            stroke_width=style.size,
            point=position,
            number=shapes.next_step_number(list(store.marks)),
        )
        store.add(self._canvas.styles.dress(step))
        self._canvas.marksChanged.emit()

    def _begin(self, tool: str, position: QPointF) -> None:
        style = self._canvas.styles.of(tool)
        stroke = begin_stroke(
            tool,
            position,
            colour=QColor(style.colour),
            stroke_width=style.size,
            blur_strength=style.strength,
            fill=style.fill,
            dash=style.dash,
            stamp=style.stamp,
        )
        self.stroke = self._canvas.styles.dress(stroke)
        self._canvas.update()

    # -- move ------------------------------------------------------------

    def move(self, position: QPointF, constrain: bool = False) -> None:
        """A move with the button held, to `position` in the document."""
        if self._erasing:
            self._erase_at(position)
        elif self.stroke is not None:
            extend_stroke(self.stroke, position, constrain=constrain)
            self._canvas.update()

    def _erase_at(self, position: QPointF) -> None:
        canvas = self._canvas
        if canvas.store.erase(position, slack=canvas.aim_slack, among=canvas.showing):
            canvas.marksChanged.emit()

    # -- release ---------------------------------------------------------

    def finish(self) -> None:
        """Commit the mark being drawn, if one is."""
        stroke, self.stroke = self.stroke, None
        if stroke is None:
            return
        canvas = self._canvas
        # `finalize_mark` is the overlay's own commit rule -- a stroke too
        # small to be deliberate is dropped rather than committed.
        finished = shapes.finalize_mark(stroke)
        if (
            isinstance(finished, shapes.Highlighter)
            and canvas.styles.of("highlighter").snap == "text"
        ):
            # Marks here are already in the image's pixels: nothing to scale.
            finished = snap_to_text(finished, canvas.document())
        if isinstance(finished, shapes.Callout):
            # Not added yet: see `LabelEntry.begin_callout`.
            canvas.labels.begin_callout(finished)
        elif finished is not None:
            canvas.store.add(finished)
            canvas.marksChanged.emit()
        canvas.update()
