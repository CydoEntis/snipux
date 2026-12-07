"""One thing to click on, however it is shown."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QApplication, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import mono_font
from .actions import Action
from .cardbuttons import CardButton, put_in_middle
from .cardface import CardFace
from .combining.picked import can_be_picked
from .combining.pickmark import PickMark
from .entries import Entry, caption_of, name_of, text_of
from .metrics import CAPTION_H, CARD_PAD, CARD_RADIUS, HELD_DIM, SCRIM

_OPENING_KEYS = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)


class Card(QWidget):
    """Opens when clicked, with Copy, View and Delete on it while it is pointed
    at."""

    opened = Signal()
    acted = Signal(object)      # an Action
    dragged = Signal()
    picked = Signal()

    def __init__(self, entry: Entry, most: QSizeF, parent: QWidget):
        """`most` is the room there is for its picture."""
        super().__init__(parent)
        self.entry = entry
        self.face = CardFace(entry, most)
        self._is_pointed_at = False
        self._pressed_at: QPoint | None = None
        self._buttons: list[CardButton] = []
        self._mark: PickMark | None = None
        self._is_among_picked = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(". ".join((text_of(entry) or name_of(entry), caption_of(entry))))
        self.setAccessibleDescription(tr("Opens it"))

    def _card_size(self) -> QSize:
        face = self.face.size
        return QSize(face.width() + 2 * CARD_PAD, face.height() + CARD_PAD + CAPTION_H)

    def _card_rect(self) -> QRectF:
        """Where the card is in this widget, logical."""
        return QRectF(self.rect())

    def _face_rect(self) -> QRectF:
        return self._card_rect().adjusted(CARD_PAD, CARD_PAD, -CARD_PAD, -CAPTION_H)

    # -- its buttons -------------------------------------------------------

    def _add_buttons(self) -> None:
        """Once it has its size."""
        self.copy_button = CardButton("copy", Action.COPY.label, self)
        self.view_button = CardButton("eye", tr("View"), self)
        self.delete_button = CardButton("trash", Action.DELETE.label, self)
        self.delete_button.warn()
        self.copy_button.clicked.connect(self._on_copy)
        self.view_button.clicked.connect(self._on_view)
        self.delete_button.clicked.connect(self._on_delete)
        self._buttons = [self.copy_button, self.view_button, self.delete_button]
        put_in_middle(self._buttons, self._face_rect())
        if can_be_picked(self.entry):
            self._mark = PickMark(self)
            self._mark.clicked.connect(self.picked)
            self._mark.put_in_corner(self._face_rect())

    def _on_copy(self) -> None:
        self.acted.emit(Action.COPY)

    def _on_view(self) -> None:
        self.opened.emit()

    def _on_delete(self) -> None:
        self.acted.emit(Action.DELETE)

    def _is_held(self) -> bool:
        return self._is_pointed_at or self.hasFocus() or self._is_picked()

    def _is_picked(self) -> bool:
        return self._mark is not None and self._mark.number is not None

    def show_picked(self, number: int | None, *, among: bool) -> None:
        """Which of them it is, if it is one; `among`, whether any are."""
        self._is_among_picked = among
        if self._mark is not None:
            self._mark.show_number(number)
            self._show_mark()
        self.update()

    def _show_mark(self) -> None:
        self._mark.setVisible(self._is_pointed_at or self._is_among_picked)

    def _point(self, at: bool) -> None:
        # Not for the keyboard: whatever has it would be covered all along.
        self._is_pointed_at = at
        for button in self._buttons:
            button.setVisible(at)
        if self._mark is not None:
            self._show_mark()
        self.update()

    # -- events ------------------------------------------------------------

    def enterEvent(self, event) -> None:
        self._point(True)

    def leaveEvent(self, event) -> None:
        self._point(False)

    def hideEvent(self, event) -> None:
        super().hideEvent(event)
        self._point(False)

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        # Taken, or it would count as a click beside it all, which closes it.
        event.accept()
        if event.button() == Qt.MouseButton.LeftButton:
            self._pressed_at = event.position().toPoint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if self._pressed_at is None:
            return
        moved = event.position().toPoint() - self._pressed_at
        if moved.manhattanLength() >= QApplication.startDragDistance():
            # Its release goes to the drag, and is not a click.
            self._pressed_at = None
            self.dragged.emit()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if event.button() != Qt.MouseButton.LeftButton or self._pressed_at is None:
            return
        self._pressed_at = None
        if self.rect().contains(event.position().toPoint()):
            self._click(event.modifiers())

    def _click(self, held: Qt.KeyboardModifier) -> None:
        # With one picked already, the next is too: View still looks at one.
        wanted = self._is_among_picked or held & Qt.KeyboardModifier.ControlModifier
        if wanted and self._mark is not None:
            self.picked.emit()
        else:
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
        face = self._face_rect()
        self.face.paint(painter, face)
        if self._is_pointed_at:
            dim = QColor(SCRIM)
            dim.setAlphaF(HELD_DIM)
            painter.fillRect(face, dim)
        painter.setFont(mono_font(11.0))
        painter.setPen(QColor(win.TEXT_MUTED))
        painter.drawText(
            QRectF(face.left(), face.bottom(), face.width(), CAPTION_H),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            caption_of(self.entry),
        )
