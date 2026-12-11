"""The box that listens for a new combination."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ....i18n import tr
from ....winchrome import ui_font
from ... import kit
from ...kit import palette
from . import keys

WIDTH = 260
_PAD = 12


class CaptureBox(QWidget):
    """Takes the keyboard while it has focus. Esc and losing focus cancel;
    Backspace or Delete alone clear, where the shortcut may be empty."""

    captured = Signal(str)
    cleared = Signal()
    cancelled = Signal()

    def __init__(self, name: str, *, clearable: bool):
        super().__init__()
        self.clearable = clearable
        self.setFixedSize(WIDTH, palette.CONTROL_H)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(tr("Press new keys for {name}", name=name))
        self.prompt = ""
        self.reset()

    def reset(self) -> None:
        self._say(tr("Press a combination…"))

    def _say(self, prompt: str) -> None:
        self.prompt = prompt
        self.setAccessibleDescription(prompt)
        self.update()

    def event(self, event: QEvent) -> bool:
        # Before the window's own shortcuts, and before Tab moves the focus.
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        if event.type() == QEvent.Type.KeyPress:
            self.keyPressEvent(event)
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        event.accept()
        key = event.key()
        if key in keys.IGNORED_KEYS:
            return
        if key in keys.MODIFIER_KEYS:
            self._show_partial(
                keys.modifiers_held(event.modifiers(), pressed=keys.MODIFIER_KEYS[key])
            )
            return
        held = keys.modifiers_held(event.modifiers())
        if not held:
            self._bare_key(key)
            return
        combination = keys.accelerator(key, held)
        if combination is None:
            self._say(tr("That key can't be used"))
        else:
            self.captured.emit(combination)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        event.accept()
        # Windows sends no press for Print Screen, only the release. Where
        # there is a press, the box has stopped listening before this.
        if event.key() in keys.PRINT_KEYS:
            self.keyPressEvent(event)
            return
        released = keys.MODIFIER_KEYS.get(event.key())
        if released is not None:
            self._show_partial(keys.modifiers_held(event.modifiers(), released=released))

    def _bare_key(self, key: int) -> None:
        if key == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif key in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and self.clearable:
            self.cleared.emit()
        elif key in keys.PRINT_KEYS:
            self.captured.emit(keys.accelerator(key, []))
        else:
            self._say(tr("Hold Ctrl, Alt, Shift or Super too"))

    def _show_partial(self, held: list[str]) -> None:
        if not held:
            self.reset()
            return
        printed = ["Ctrl" if name == "Control" else name for name in held]
        self._say(" + ".join([*printed, "…"]))

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.cancelled.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        accent = QColor(palette.accent())
        fill = QColor(accent)
        fill.setAlphaF(0.07)
        painter.setBrush(fill)
        painter.setPen(QPen(accent, 1, Qt.PenStyle.DashLine))
        outline = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(outline, palette.CONTROL_RADIUS, palette.CONTROL_RADIUS)
        self._paint_words(painter, accent)
        if self.hasFocus():
            kit.paint_ring(painter, QRectF(self.rect()), palette.CONTROL_RADIUS)
        painter.end()

    def _paint_words(self, painter: QPainter, accent: QColor) -> None:
        inside = self.rect().adjusted(_PAD, 0, -_PAD, 0)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.setFont(ui_font(11, 400))
        keys_help = tr("Esc · ⌫ clears") if self.clearable else tr("Esc cancels")
        taken = painter.fontMetrics().horizontalAdvance(keys_help)
        # The prompt matters more: the reminder goes when both cannot fit.
        painter.setFont(ui_font(13, 400))
        room = inside.width() - taken - 10
        if painter.fontMetrics().horizontalAdvance(self.prompt) <= room:
            painter.setFont(ui_font(11, 400))
            painter.setPen(QColor(palette.TEXT_2))
            painter.drawText(inside, middle | Qt.AlignmentFlag.AlignRight, keys_help)
            painter.setFont(ui_font(13, 400))
        else:
            room = inside.width()
        painter.setPen(accent)
        prompt = painter.fontMetrics().elidedText(self.prompt, Qt.TextElideMode.ElideRight, room)
        painter.drawText(inside, middle | Qt.AlignmentFlag.AlignLeft, prompt)
