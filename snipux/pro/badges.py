"""The small "Pro" on what a locked feature is reached from. Shown only
while Pro is enforced and the feature is locked."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QLabel, QWidget

from ..i18n import tr
from ..winchrome import ui_font
from . import is_enforced, is_locked
from .checking import changes

_FILL = "#f5b84b"
_TEXT = "#1b1c20"
_HEIGHT = 16


class ProBadge(QLabel):
    """Pinned to the top right corner of `host`, over its edge."""

    def __init__(self, host: QWidget, feature: str):
        super().__init__(tr("Pro"), host)
        self._feature = feature
        self.setFont(ui_font(10, 600))
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            f"background: {_FILL}; color: {_TEXT}; border-radius: {_HEIGHT // 2}px;"
            " padding: 0 6px;"
        )
        self.setFixedHeight(_HEIGHT)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        changes().changed.connect(self.refresh)
        host.installEventFilter(self)
        self.refresh()

    def refresh(self) -> None:
        self.adjustSize()
        self._place()
        self.setVisible(is_locked(self._feature))
        self.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize:
            self._place()
        return False

    def _place(self) -> None:
        host = self.parentWidget()
        self.move(max(0, host.width() - self.width() - 2), 2)


def attach_badge(host: QWidget, feature: str) -> ProBadge | None:
    """None while Pro is not enforced: nothing is added at all."""
    return ProBadge(host, feature) if is_enforced() else None


def paint_badge(painter: QPainter, right: float, top: float) -> None:
    """The same pill, for a widget that paints itself, ending at `right`."""
    painter.save()
    painter.setFont(ui_font(10, 600))
    text = tr("Pro")
    width = painter.fontMetrics().horizontalAdvance(text) + 12
    rect = QRectF(right - width, top, width, _HEIGHT)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(_FILL))
    painter.drawRoundedRect(rect, _HEIGHT / 2, _HEIGHT / 2)
    painter.setPen(QColor(_TEXT))
    painter.drawText(rect, int(Qt.AlignmentFlag.AlignCenter), text)
    painter.restore()

