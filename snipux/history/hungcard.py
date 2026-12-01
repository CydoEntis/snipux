"""One thing pegged to the line."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPen
from PyQt6.QtWidgets import QPushButton, QWidget

from ..design import tokens
from ..winchrome import mono_font
from .actions import Action
from .cardface import CardFace, glyph
from .entries import Entry, caption_of, name_of, text_of
from .metrics import (
    CAPTION_H,
    CARD_PAD,
    CARD_RADIUS,
    PEG,
    PEG_H,
    PEG_OVERLAP,
    PEG_SHADE,
    PEG_W,
    SWING_ROOM,
)

_OPENING_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
# Degrees. How a card hangs depends only on where it is on the line, so it
# does not jump when the line is rebuilt.
_TILTS = (-1.3, 0.9, -0.6, 1.4, -1.0, 0.7)
_BUTTON = 26


class HungCard(QWidget):
    """A card that opens when clicked, with Copy and Delete on it while it is
    pointed at. It hangs at an angle until then."""

    opened = pyqtSignal()
    acted = pyqtSignal(object)      # an Action

    def __init__(self, entry: Entry, place: int, picture_h: int, parent: QWidget):
        super().__init__(parent)
        self.entry = entry
        self._tilt = _TILTS[place % len(_TILTS)]
        self._swing = 0.0
        self._face = CardFace(entry, picture_h)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(". ".join((text_of(entry) or name_of(entry), caption_of(entry))))
        self.setAccessibleDescription("Opens it")
        card = self._card_size()
        self.resize(
            card.width() + 2 * SWING_ROOM,
            card.height() + PEG_H - PEG_OVERLAP + SWING_ROOM,
        )
        self.copy_button = self._add_button(Action.COPY, "copy", 2)
        self.delete_button = self._add_button(Action.DELETE, "trash", 1)

    def _card_size(self) -> QSize:
        face = self._face.size
        return QSize(face.width() + 2 * CARD_PAD, face.height() + CARD_PAD + CAPTION_H)

    def _card_rect(self) -> QRectF:
        size = self._card_size()
        return QRectF(SWING_ROOM, PEG_H - PEG_OVERLAP, size.width(), size.height())

    def _add_button(self, action: Action, icon: str, from_right: int) -> QPushButton:
        button = QPushButton(self)
        button.setIcon(glyph(icon))
        button.setToolTip(action.value)
        button.setAccessibleName(action.value)
        # The keys do the same to the card that has the keyboard, so these
        # need no stop of their own on the way along the line.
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

    # -- hanging -----------------------------------------------------------

    @property
    def pegged_at(self) -> int:
        """Where the rope goes behind it, along its own width."""
        return self.width() // 2

    def set_swing(self, degrees: float) -> None:
        self._swing = degrees
        self.update()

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
        # Taken, or it would count as a click beside the line, which closes it.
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
        if not self._is_held():
            peg = QPointF(self.pegged_at, 0)
            painter.translate(peg)
            painter.rotate(self._tilt + self._swing)
            painter.translate(-peg)
        self._paint_card(painter)
        self._paint_peg(painter)
        painter.end()

    def _paint_card(self, painter: QPainter) -> None:
        win = tokens.Win
        card = self._card_rect()
        edge = tokens.Color.ACCENT if self._is_held() else win.CONTROL_BORDER_HOVER
        painter.setPen(QPen(QColor(edge), 1.5))
        painter.setBrush(QColor(win.CONTROL_BG))
        painter.drawRoundedRect(card, CARD_RADIUS, CARD_RADIUS)
        face = card.adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -CAPTION_H)
        self._face.paint(painter, face)
        painter.setFont(mono_font(11.0))
        painter.setPen(QColor(win.TEXT_MUTED))
        painter.drawText(
            QRectF(face.left(), face.bottom(), face.width(), CAPTION_H),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            caption_of(self.entry),
        )

    def _paint_peg(self, painter: QPainter) -> None:
        peg = QRectF(self.pegged_at - PEG_W / 2, 0.5, PEG_W, PEG_H)
        painter.setPen(QPen(QColor(PEG_SHADE), 1))
        painter.setBrush(QColor(PEG))
        painter.drawRoundedRect(peg, 3, 3)
        spring = peg.top() + PEG_H * 0.4
        painter.setPen(QPen(QColor(PEG_SHADE), 2))
        painter.drawLine(QPointF(peg.left(), spring), QPointF(peg.right(), spring))


def _button_style() -> str:
    win = tokens.Win
    return (
        f"QPushButton {{ background: {win.CONTROL_BG}; border: none; border-radius: 6px; }}"
        f"QPushButton:hover {{ background: {win.SELECTED_BG}; }}"
    )
