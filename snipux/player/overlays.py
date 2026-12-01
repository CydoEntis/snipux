"""What sits over the canvas: the zoom and the transport."""

from __future__ import annotations

from ..design import tokens
from ..winchrome import ZoomBadge
from .canvas import VideoCanvas
from .transport import TransportBar

_M = tokens.PlayerMetric


class Overlays:
    """Floating children of the canvas, positioned by hand: the design has
    both *over* the picture, and a layout would reserve space and
    shrink it."""

    def __init__(self, canvas: VideoCanvas):
        self._canvas = canvas
        self.zoom_badge = ZoomBadge(canvas)
        self.zoom_badge.zoomChanged.connect(canvas.set_zoom)
        self.transport = TransportBar(canvas)

    def place(self) -> None:
        inset_x, inset_y = _M.BADGE_INSET
        self.zoom_badge.adjustSize()
        self.zoom_badge.move(
            self._canvas.width() - self.zoom_badge.width() - inset_x, inset_y
        )
        self.transport.move(
            round((self._canvas.width() - self.transport.width()) / 2),
            self._canvas.height() - self.transport.height() - _M.BAR_BOTTOM,
        )
        for widget in (self.zoom_badge, self.transport):
            widget.raise_()
