"""One thing to click on, however it is shown."""

from __future__ import annotations

from PyQt6.QtCore import QRectF, QSize, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QPushButton, QWidget

from ..design import tokens
from ..winchrome import mono_font
from .actions import Action
from .cardface import CardFace, glyph
from .entries import Entry, caption_of, name_of, text_of
from .metrics import CAPTION_H, CARD_PAD, CARD_RADIUS

_OPENING_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
_BUTTON = 26


class Card(QWidget):
    """Opens when clicked, with Copy and Delete on it while it is pointed at
    or has the keyboard."""

    opened = pyqtSignal()
    acted = pyqtSignal(object)      # an Action

    def __init__(self, entry: Entry, most: QSizeF, parent: QWidget):
        """`most` is the room there is for its picture."""
        super().__init__(parent)
        self.entry = entry
        self.face = CardFace(entry, most)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(". ".join((text_of(entry) or name_of(entry), caption_of(entry))))
        self.setAccessibleDescription("Opens it")

    def _card_size(self) -> QSize:
        face = self.face.size
        return QSize(face.width() + 2 * CARD_PAD, face.height() + CARD_PAD + CAPTION_H)

    def _card_rect(self) -> QRectF:
        """Where the card is in this widget, logical."""
        return QRectF(self.rect())

    # -- its buttons -------------------------------------------------------

    def _add_buttons(self) -> None:
        """Once it has its size."""
        self.copy_button = self._add_button(Action.COPY, "copy", 2)
        self.delete_button = self._add_button(Action.DELETE, "trash", 1)

    def _add_button(self, action: Action, icon: str, from_right: int) -> QPushButton:
        button = QPushButton(self)
        button.setIcon(glyph(icon))
        button.setToolTip(action.value)
        button.setAccessibleName(action.value)
        # The keys do the same to the card that has the keyboard, so these
        # need no stop of their own on the way along.
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setStyleSheet(_button_style())
        card = self._card_rect()
        button.setGeometry(
            round(card.right()) - CARD_PAD - from_right * _BUTTON,
            round(card.bottom()) - (CAPTION_H + _BUTTON) // 2,
            _BUTTON, _BUTTON,
        )
        button.setProperty("action", action)
        button.clicked.connect(self._on_button)
        button.hide()
        return button

    def _on_button(self) -> None:
        self.acted.emit(self.sender().property("action"))

    def _is_held(self) -> bool:
        return self.underMouse() or self.hasFocus()

    def _show_held(self) -> None:
        held = self._is_held()
        self.copy_button.setVisible(held)
        self.delete_button.setVisible(held)
        self.update()

    # -- events ------------------------------------------------------------

    def enterEvent(self, event) -> None:
        self._show_held()

    def leaveEvent(self, event) -> None:
        self._show_held()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._show_held()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._show_held()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Taken, or it would count as a click beside it all, which closes it.
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.opened.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _OPENING_KEYS:
            event.accept()
            self.opened.emit()
            return
        super().keyPressEvent(event)

    # -- paint -------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self._paint(painter)
        painter.end()

    def _paint(self, painter: QPainter) -> None:
        win = tokens.Win
        # In by the pen, which is half outside what it draws.
        card = self._card_rect().adjusted(1, 1, -1, -1)
        edge = tokens.Color.ACCENT if self._is_held() else win.CONTROL_BORDER_HOVER
        painter.setPen(QPen(QColor(edge), 1.5))
        painter.setBrush(QColor(win.CONTROL_BG))
        painter.drawRoundedRect(card, CARD_RADIUS, CARD_RADIUS)
        face = self._card_rect().adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -CAPTION_H)
        self.face.paint(painter, face)
        painter.setFont(mono_font(11.0))
        painter.setPen(QColor(win.TEXT_MUTED))
        painter.drawText(
            QRectF(face.left(), face.bottom(), face.width(), CAPTION_H),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            caption_of(self.entry),
        )


def _button_style() -> str:
    win = tokens.Win
    return (
        f"QPushButton {{ background: {win.CONTROL_BG}; border: none; border-radius: 6px; }}"
        f"QPushButton:hover {{ background: {win.SELECTED_BG}; }}"
    )
