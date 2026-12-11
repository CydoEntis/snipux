"""The rectangle being snipped, and what is known about how it came to be."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRect, QRectF
from PySide6.QtGui import QPainterPath

from snipux.overlay import selectionframe
from snipux.overlay.selectionframe import Handle


class Selection:
    """State only: `OverlayWindow.set_selection` is what changes it, because
    everything else on screen follows.

    Every rect goes through `QRectF` before its edges are read: `QRect`'s
    right and bottom are inclusive, one pixel short of where they are drawn.
    """

    def __init__(self):
        # Window-local logical. None until something is selected.
        self.rect: QRect | None = None
        # Where the selection's drag began, window-local, kept after the
        # drag ends: the monitor it is on keeps the chrome, so a selection
        # carried over a bezel does not take its toolbar along (`Placement.
        # monitor`). None when it came from no drag, where the rect's own
        # monitor is the better answer.
        self.anchor: QPointF | None = None
        # A freeform selection's outline, window-local; `rect` is its bounds.
        self.outline: QPainterPath | None = None
        # The rectangle is one the window recalled by itself and the user
        # has not adopted -- by drawing in it, resizing it or picking a
        # tool. Until then flipping to record does not arm it, and a press
        # inside it with no tool armed reframes.
        self.recalled = False
        # From that recall for as long as the rectangle stands, adopted or
        # not. It was never committed, so `instant` has nothing that will
        # finish it and the bar has to stay up.
        self.opened_on_region = False

    def place(
        self, rect: QRect | QRectF | None, pictured: QRect,
        outline: QPainterPath | None = None,
    ) -> None:
        if rect is None:
            self.anchor = None
            self.opened_on_region = False
        # Every route to a selection but the recall is one the user asked
        # for; the recall sets this again afterwards.
        self.recalled = False
        self.rect = None if rect is None else _clamped(rect, pictured)
        self.outline = None if rect is None else outline

    def contains(self, pos: QPointF) -> bool:
        return self.rect is not None and QRectF(self.rect).contains(pos)

    def corner_handle_rect(self, handle: Handle) -> QRectF:
        return selectionframe.corner_handle_rect(QRectF(self.rect), handle)

    def edge_handle_rect(self, handle: Handle) -> QRectF:
        return selectionframe.edge_handle_rect(QRectF(self.rect), handle)

    def corner_hit_rect(self, handle: Handle) -> QRectF:
        return selectionframe.corner_hit_rect(QRectF(self.rect), handle)

    def handle_at(self, pos: QPointF) -> Handle | None:
        if self.rect is None:
            return None
        return selectionframe.handle_at(QRectF(self.rect), pos)


def _clamped(rect: QRect | QRectF, pictured: QRect) -> QRect | QRectF:
    """Only what was photographed can be selected. A drag carried past the
    edge of the screen -- onto the next monitor, where this picture ends --
    used to keep growing, and the snip came out with solid black where it
    ran off, its handles out of reach.

    Each kind of rectangle is kept as the kind it came in as.
    """
    if isinstance(rect, QRectF):
        clamped = rect.intersected(QRectF(pictured))
    else:
        clamped = rect.intersected(pictured)
    return rect if clamped.isEmpty() else clamped
