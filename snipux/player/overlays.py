"""What sits over the canvas: the two badges and the transport."""

from __future__ import annotations

from PyQt6.QtCore import QSize

from ..design import tokens
from ..winchrome import Badge, ZoomBadge
from .canvas import VideoCanvas
from .times import format_clock
from .transport import TransportBar
from .trim import TrimState

_M = tokens.PlayerMetric
_C = tokens.PlayerColor


class SizeBadge(Badge):
    def show_edit(self, size: QSize, trim: TrimState, mark_count: int) -> None:
        dimensions = f"{size.width()} × {size.height()}" if not size.isEmpty() else "—"
        self.setText(f"{dimensions}  ·  {_trim_text(trim, mark_count)}")
        self.setStyleSheet(
            self.styleSheet().split("color:")[0]
            + f"color: {_C.KEPT_FG if trim.trimmed else _C.BADGE_FG};"
        )
        self.adjustSize()


def _trim_text(trim: TrimState, mark_count: int) -> str:
    text = f"trimmed to {format_clock(trim.kept)}" if trim.trimmed else "full length"
    if mark_count:
        text += "  ·  1 mark" if mark_count == 1 else f"  ·  {mark_count} marks"
    return text


class Overlays:
    """Floating children of the canvas, positioned by hand: the design has
    all three *over* the picture, and a layout would reserve space and
    shrink it."""

    def __init__(self, canvas: VideoCanvas):
        self._canvas = canvas
        self.size_badge = SizeBadge(canvas)
        self.zoom_badge = ZoomBadge(canvas)
        self.zoom_badge.zoomChanged.connect(canvas.set_zoom)
        self.transport = TransportBar(canvas)

    def place(self) -> None:
        inset_x, inset_y = _M.BADGE_INSET
        self.size_badge.move(inset_x, inset_y)
        self.zoom_badge.adjustSize()
        self.zoom_badge.move(
            self._canvas.width() - self.zoom_badge.width() - inset_x, inset_y
        )
        self.transport.move(
            round((self._canvas.width() - self.transport.width()) / 2),
            self._canvas.height() - self.transport.height() - _M.BAR_BOTTOM,
        )
        for widget in (self.size_badge, self.zoom_badge, self.transport):
            widget.raise_()

    @property
    def transport_height(self) -> int:
        """From the bottom of the canvas to the top of the transport."""
        return self._canvas.height() - self.transport.y()
