"""The dark rounded ground a rail, a bar or a menu sits on."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QVBoxLayout, QWidget

from . import shadow, style


class Separator(QFrame):
    """The 1px rule between groups, upright in a row and flat in a column."""

    def __init__(self, parent: QWidget | None = None, *, upright: bool = True):
        super().__init__(parent)
        self._upright = upright
        margin = style.Metric.SEPARATOR_MARGIN
        if upright:
            self.setFixedSize(1 + 2 * margin, style.Metric.SEPARATOR_H)
        else:
            self.setFixedHeight(1 + 2 * margin)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        margin = style.Metric.SEPARATOR_MARGIN
        if self._upright:
            painter.fillRect(margin, 0, 1, self.height(), style.colour("separator"))
        else:
            painter.fillRect(0, margin, self.width(), 1, style.colour("separator"))
        painter.end()


class Surface(QWidget):
    """A solid rounded panel with a row or a column of widgets in it.

    It swallows its own presses: unaccepted, one would reach the overlay and
    be read as ink, a resize or a new region.

    `tip_side` is where its buttons' tooltips open, "above" or "below".
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        ground: str = "bar",
        radius: int = style.Metric.BAR_RADIUS,
        padding: int = style.Metric.BAR_PAD,
        spacing: int = style.Metric.GAP,
        vertical: bool = False,
    ):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._ground = ground
        self._radius = radius
        self._vertical = vertical
        self.tip_side = "above"
        self.row: QBoxLayout = QVBoxLayout(self) if vertical else QHBoxLayout(self)
        self.row.setContentsMargins(padding, padding, padding, padding)
        self.row.setSpacing(spacing)
        shadow.cast(self, radius)

    def add(self, widget: QWidget) -> QWidget:
        self.row.addWidget(widget)
        return widget

    def add_gap(self, size: int = style.Metric.GROUP_GAP) -> None:
        """The space between two groups. A layout adds no spacing of its own
        next to one, so this is the whole of it."""
        self.row.addSpacing(size)

    def add_separator(self) -> Separator:
        return self.add(Separator(self, upright=not self._vertical))

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour(self._ground))
        ring = "menu_ring" if self._ground == "menu" else "ring"
        painter.setPen(QPen(style.colour(ring), 1))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius
        )
        painter.end()

    def mousePressEvent(self, event) -> None:
        event.accept()

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        event.accept()
