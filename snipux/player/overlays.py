"""What sits over the canvas: the zoom and the shelf of effects."""

from __future__ import annotations

from ..design import tokens
from ..winchrome import ZoomBadge
from .canvas import VideoCanvas
from .effects.shelf import EffectsShelf

_M = tokens.PlayerMetric
_INSET = 14


class Overlays:
    """Floating children of the canvas, positioned by hand: the design has
    both *over* the picture, and a layout would reserve space and
    shrink it."""

    def __init__(self, canvas: VideoCanvas):
        self._canvas = canvas
        self.zoom_badge = ZoomBadge(canvas)
        self.zoom_badge.zoomChanged.connect(canvas.set_zoom)
        self.zoom_badge.fitRequested.connect(canvas.fit)
        canvas.zoomShown.connect(self.zoom_badge.show_zoom)
        self.shelf = EffectsShelf(canvas)

    @property
    def floor(self) -> float:
        """Where what is at the bottom of the canvas begins."""
        return self._canvas.height() if self.shelf.isHidden() else self.shelf.y()

    def place(self) -> None:
        canvas = self._canvas
        height = self.shelf.sizeHint().height()
        width = self.shelf.width_in(canvas.width() - 2 * _INSET)
        self.shelf.setGeometry(
            round((canvas.width() - width) / 2), canvas.height() - height - 10, width, height
        )
        self.zoom_badge.adjustSize()
        self.zoom_badge.move(_INSET, int(self.floor) - self.zoom_badge.height() - _INSET)
        for widget in (self.zoom_badge, self.shelf):
            widget.raise_()
