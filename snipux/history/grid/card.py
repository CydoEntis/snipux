"""One thing in the grid."""

from __future__ import annotations

from PySide6.QtCore import QMargins
from PySide6.QtWidgets import QWidget

from ..card import Card, Context
from ..entries import Entry
from ..metrics import SHADOW

# No more than the gap between cards allows, or one would cover the next's edge.
_SIDE = SHADOW - 2
# More below, where the shadow falls.
MARGINS = QMargins(_SIDE, _SIDE, _SIDE, _SIDE + 8)


class GridCard(Card):
    def __init__(self, entry: Entry, context: Context, width: int, parent: QWidget):
        super().__init__(entry, context, width, MARGINS, parent)
