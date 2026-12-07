"""What on a card picks it."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QAbstractButton, QWidget

from ...design import tokens
from ...i18n import tr
from ...winchrome import ui_font
from ..metrics import PICK_IN, PICK_MARK


class PickMark(QAbstractButton):
    """An empty ring, or which of the picked ones it is."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.number: int | None = None
        self.setFixedSize(PICK_MARK, PICK_MARK)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # The card has the keyboard, and Insert picks it.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setToolTip(tr("Pick it to join with others, or to compare with one"))
        self.setAccessibleName(tr("Pick"))
        self.hide()

    def put_in_corner(self, face: QRectF) -> None:
        self.move(round(face.left()) + PICK_IN, round(face.top()) + PICK_IN)

    def show_number(self, number: int | None) -> None:
        self.number = number
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        ground = QColor(tokens.Surface.SCRIM)
        ground.setAlphaF(0.6)
        picked = self.number is not None
        painter.setPen(QPen(QColor(tokens.Win.ICON_ACTIVE), 2))
        painter.setBrush(QColor(tokens.Color.ACCENT) if picked else ground)
        painter.drawEllipse(ring)
        if picked:
            painter.setPen(QColor(tokens.Color.ACCENT_FG))
            painter.setFont(ui_font(13.0, 700))
            painter.drawText(ring, Qt.AlignmentFlag.AlignCenter, str(self.number))
        painter.end()
