"""What an `EntryRow` shows its entry in, and the field it is edited in."""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QKeyEvent
from PyQt6.QtWidgets import QLabel, QLineEdit, QSizePolicy, QWidget

from ..winchrome import _mono_font


class EntryText(QLabel):
    """An entry as its row shows it: elided, with the whole of it in a
    tooltip when it does not fit.

    Elided rather than left to size itself: a label as wide as a long
    pattern widens the pane, the pane never scrolls sideways, and the row's
    remove control is what would end up out of sight.
    """

    def __init__(self, text: str, parent: QWidget | None = None):
        super().__init__(parent)
        self._full = ""
        # Plain, always: an entry is whatever the user typed, and `<b>` in
        # a hide list is text to hide, not markup to render.
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setFont(_mono_font(12))
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.set_full_text(text)

    def full_text(self) -> str:
        return self._full

    def set_full_text(self, text: str) -> None:
        self._full = text
        self._elide()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        shown = self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, self.width()
        )
        self.setText(shown)
        self.setToolTip("" if shown == self._full else self._full)


class RowEditor(QLineEdit):
    """The field an `EntryRow` becomes while it is being edited.

    Enter, Escape and focus leaving are all caught here rather than read off
    `editingFinished`: that has no notion of abandoning an edit, and on
    focus loss it only fires if the text changed -- so a row clicked and
    then left untouched would stay open as a field.
    """

    committed = pyqtSignal()
    abandoned = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.abandoned.emit()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Accepted rather than passed up: Enter here finishes this row
            # and nothing else in the window.
            self.committed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.committed.emit()
