"""The panel a group of settings sits in."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import QVBoxLayout, QWidget

from . import palette


class Card(QWidget):
    """A rounded panel, a hairline between each child and the next.

    A child with a `card_fill()` method has that colour painted behind it
    here, so it is clipped to the panel's corners; it calls `update()` on
    the card when the answer changes. `padding` is (vertical, horizontal),
    for a card holding something other than rows.
    """

    def __init__(self, *children: QWidget, padding: tuple[int, int] = (0, 0)):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(padding[1], padding[0], padding[1], padding[0])
        column.setSpacing(1)
        for child in children:
            self.add(child)

    def add(self, child: QWidget) -> None:
        self.layout().addWidget(child)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        outline = QPainterPath()
        outline.addRoundedRect(QRectF(self.rect()), palette.CARD_RADIUS, palette.CARD_RADIUS)
        painter.setClipPath(outline)
        painter.fillPath(outline, QColor(palette.BG_GROUP))
        self._paint_children(painter)
        painter.end()

    def _paint_children(self, painter: QPainter) -> None:
        layout = self.layout()
        children = [layout.itemAt(i).widget() for i in range(layout.count())]
        shown = [child for child in children if child is not None and not child.isHidden()]
        for index, child in enumerate(shown):
            fill = getattr(child, "card_fill", lambda: None)()
            if fill is not None:
                painter.fillRect(child.geometry(), QColor(fill))
            if index:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                painter.fillRect(
                    0, child.y() - 1, self.width(), 1, QColor(palette.LINE_ROW)
                )
