"""A line at the edge chosen in Settings, saying what was just done, with Undo where it can be."""

from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, QTimer, Signal
from PySide6.QtGui import QMouseEvent, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import ui_font
from .buttons import link_button
from .metrics import PANEL, TEXT, TOAST_MS
from .paint import panel

_SLIDE_MS, _SLIDE = 200, 8


class Toast(QWidget):
    undo_asked = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 10, 8)
        row.setSpacing(12)
        self.label = QLabel(self)
        self.label.setFont(ui_font(13.0, 400))
        self.label.setStyleSheet(f"color: {TEXT}; background: transparent;")
        self.label.setMinimumHeight(26)
        row.addWidget(self.label)
        self.undo_button = link_button(tr("Undo"), tokens.Color.ACCENT, self)
        self.undo_button.clicked.connect(self._on_undo)
        row.addWidget(self.undo_button)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(_SLIDE_MS)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._room = QRect()
        self._place_name = setup_desktop.load_toast_place()
        self.hide()

    def say(self, text: str, *, undo_ms: int = 0) -> None:
        """`undo_ms`: how long Undo is offered for, where it is."""
        self._place_name = setup_desktop.load_toast_place()
        self.label.setText(text)
        self.undo_button.setVisible(undo_ms > 0)
        self.show()
        self.raise_()
        self._place()
        self._slide.setStartValue(self.pos() + QPoint(0, _SLIDE))
        self._slide.setEndValue(self.pos())
        self._slide.start()
        self._timer.start(undo_ms or TOAST_MS)

    @property
    def text(self) -> str:
        return "" if self.isHidden() else self.label.text()

    @property
    def side(self) -> str:
        """The edge it keeps to: "left", "right" or "centre"."""
        return self._place_name.partition("_")[2]

    def keep_in(self, room: QRect) -> None:
        """What it may stand at the edges of."""
        self._room = room
        if not self.isHidden():
            self._slide.stop()
            self._place()

    def _place(self) -> None:
        self.layout().activate()
        self.adjustSize()
        room = self._room
        left = {
            "left": room.left(),
            "right": room.left() + room.width() - self.width(),
        }.get(self.side, room.center().x() + 1 - self.width() // 2)
        at_top = self._place_name.startswith("top")
        self.move(left, room.top() if at_top else room.top() + room.height() - self.height())

    def _on_undo(self) -> None:
        self.hide()
        self.undo_asked.emit()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        panel(painter, QRectF(self.rect()), 10, PANEL)
        painter.end()
