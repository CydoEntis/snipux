"""Where the rail goes: beside its selection, or where the user dragged it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize

from snipux import setup_desktop
from snipux.rail import rail_position
from snipux.toolbar.placement import resolve
from snipux.toolbar.placer import BarPlacer


class RailPlacer(BarPlacer):
    """`BarPlacer`'s memory and dragging, placed by `rail_position`.

    A drag counts as remembered only where the selection leaves no room below
    or above it, which is also the only time the memory is used.
    """

    def __init__(self) -> None:
        super().__init__()
        # "below", "above" or "inside": which way menus and tooltips open.
        self.side = "below"

    def top_left(self, size: QSize) -> QPoint:
        point, self.side = rail_position(QRectF(self._selection), self._bounds, size)
        position = self._dragged
        if position is None and self.side == "inside":
            position = self.remembered
        if position is None:
            self._monitor = setup_desktop.BAR_ON_OWN_MONITOR
            return point
        self._monitor, point = resolve(position, self._bounds, self._elsewhere, size)
        return point

    def _has_room(self, size: QSize) -> bool:
        return rail_position(QRectF(self._selection), self._bounds, size)[1] != "inside"
