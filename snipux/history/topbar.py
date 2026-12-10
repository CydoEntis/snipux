"""The bar across the top of the line and the grid: search, how many there are,
which view, and close."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import design
from ..design import tokens
from ..i18n import tr
from ..winchrome import mono_font
from .buttons import icon_button
from .metrics import BAR_TOP, PANEL, SEARCH_W, TEXT_ICON, TEXT_QUIET, WELL
from .paint import faded, panel, rounded

_VIEWS = (("clothesline", tr("Clothesline")), ("grid", tr("Grid")))


class TopBar(QWidget):
    view_chosen = Signal(str)
    close_asked = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(5, 5, 5, 5)
        self._row.setSpacing(6)
        self.count = QLabel(self)
        self.count.setFont(mono_font(12.0, 500))
        self.count.setStyleSheet(f"color: {TEXT_QUIET}; background: transparent; padding: 0 6px;")
        self._row.addWidget(self.count)
        self.switch = _ViewSwitch(self)
        self.switch.chosen.connect(self.view_chosen)
        self._row.addWidget(self.switch)
        self.close_button = icon_button("close", tr("Close"), self, tr("Close") + "  Esc")
        self.close_button.clicked.connect(self.close_asked)
        self._row.addWidget(self.close_button)

    def take_search(self, search: QWidget) -> None:
        search.setFixedWidth(SEARCH_W)
        self._row.insertWidget(0, search)
        search.show()

    def show_count(self, text: str) -> None:
        self.count.setText(text)
        self.place()

    def place(self) -> None:
        """In the middle, at the top of whatever holds it."""
        self._row.activate()
        self.adjustSize()
        room = self.parentWidget().contentsRect()
        self.move(room.x() + (room.width() - self.width()) // 2, room.y() + BAR_TOP)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel(painter, QRectF(self.rect()), 10, faded(PANEL, 0.92))
        painter.end()


class _ViewSwitch(QWidget):
    """Two icons on a dark track, the one showing filled."""

    chosen = Signal(str)

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(2)
        self.buttons = {}
        for name, label in _VIEWS:
            button = icon_button(name, label, self, f"{label}  G")
            button.setFixedSize(QSize(30, 28))
            button.setCheckable(True)
            button.setProperty("view", name)
            button.clicked.connect(self._on_clicked)
            self.buttons[name] = button
            row.addWidget(button)

    def show_view(self, view: str) -> None:
        for name, button in self.buttons.items():
            button.setChecked(name == view)
            colour = tokens.Color.ACCENT if name == view else TEXT_ICON
            button.setIcon(design.icon(name, colour))

    def _on_clicked(self) -> None:
        name = self.sender().property("view")
        self.show_view(name)
        self.chosen.emit(name)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rounded(painter, QRectF(self.rect()), 8, WELL)
        painter.end()

    def sizeHint(self) -> QSize:
        return self.layout().sizeHint()

    def focusNextPrevChild(self, forward: bool) -> bool:
        return False
