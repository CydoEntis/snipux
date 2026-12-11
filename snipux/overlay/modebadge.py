"""The label by the selection saying which capture mode made it.

Only says so: it takes no clicks. Settings picks which side of the selection
it sits on, or turns it off.
"""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QPainter

from snipux import setup_desktop
from snipux.design import tokens
from snipux.overlay import chips, selectionframe
from snipux.overlay.part import OverlayPart
from snipux.rail import icons


class ModeBadge(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.spot = setup_desktop.load_mode_badge()

    def rect(self) -> QRectF | None:
        """Window-local logical. None when there is no badge to show: it is
        off, a drag is under way, or the capture bar is up and says it already."""
        window = self.window
        if (
            self.spot == "off"
            or window.selection.rect is None
            or not window.chooser.folded
        ):
            return None
        selection = QRectF(window.selection.rect)
        bounds = window.placement.bounds()
        size = chips.icon_chip_size(self._text())
        if self.spot.startswith("top"):
            return _above(self.spot, selection, bounds, size, window.chips.rects())
        rail = window.recording.rail or window.bar
        taken = None if rail.isHidden() else QRectF(rail.geometry())
        return _below(self.spot, selection, bounds, size, taken)

    def paint(self, painter: QPainter) -> None:
        rect = self.rect()
        if rect is None:
            return
        chips.paint_icon_chip(painter, rect, self.window.chooser.glyph, self._text())

    def _text(self) -> str:
        return tokens.mode_label(self.window.chooser.mode)


def _above(spot, selection, bounds, size: QSizeF, others) -> QRectF:
    """Level with the size and Frozen chips, and moved past either one it
    would cover."""
    size_chip, frozen = others
    if spot == "top_centre":
        left = selection.center().x() - size.width() / 2
    else:
        left = size_chip.right() + selectionframe.CHIP_GAP
    rect = QRectF(QPointF(left, size_chip.top()), size)
    for chip in (size_chip, frozen):
        if rect.intersects(chip):
            rect.moveLeft(chip.right() + selectionframe.CHIP_GAP)
    return _held_inside(rect, bounds)


def _below(spot, selection, bounds, size: QSizeF, rail: QRectF | None) -> QRectF:
    """Under a bottom corner, or just inside it when the screen ends there or
    the toolbar is in the way."""
    if spot == "bottom_right":
        left = selection.right() - size.width()
    else:
        left = selection.left()
    rect = QRectF(QPointF(left, selection.bottom() + selectionframe.CHIP_GAP), size)
    rect = _held_inside(rect, bounds)
    if rect.top() < selection.bottom() or (rail is not None and rect.intersects(rail)):
        rect.moveBottom(min(selection.bottom(), bounds.bottom()) - selectionframe.CHIP_INSET)
    return rect


def _held_inside(rect: QRectF, bounds: QRectF) -> QRectF:
    rect.moveLeft(max(bounds.left(), min(rect.left(), bounds.right() - rect.width())))
    rect.moveTop(max(bounds.top(), min(rect.top(), bounds.bottom() - rect.height())))
    return rect
