"""The title bar's file: a mark saying what kind it is, and its name, which
can be typed over to rename it."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QLineEdit, QWidget

from ..i18n import tr
from ..winchrome import ui_font

_IMAGE = "#b6e34d"
_RECORDING = "#a78bfa"
_MOST_W = 460
_CSS = (
    "QLineEdit { background: transparent; border: 1px solid transparent;"
    " border-radius: 6px; color: #f4f4f5; padding: 2px 5px; }"
    "QLineEdit:hover:!read-only { border-color: rgba(255, 255, 255, 0.12); }"
    "QLineEdit:focus:!read-only { border-color: #b6e34d; background: #0b0c0e; }"
)


class TypeMark(QWidget):
    def __init__(self):
        super().__init__()
        self.recording = False
        self.setFixedSize(14, 14)

    def show_kind(self, recording: bool) -> None:
        self.recording = recording
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(_RECORDING if self.recording else _IMAGE), 2))
        painter.drawRoundedRect(QRectF(1.5, 1.5, 11, 11), 3, 3)
        painter.end()


class NameEdit(QLineEdit):
    """Enter or clicking away renames; Escape puts the name back."""

    renamed = Signal(str)

    def __init__(self):
        super().__init__()
        self._name = ""
        self.setFont(ui_font(13, 500))
        self.setStyleSheet(_CSS)
        # Only a click takes the keyboard: the page's letters pick tools.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName(tr("File name"))
        self.editingFinished.connect(self._finish)
        self.textChanged.connect(self._fit)

    def show_name(self, name: str, *, renamable: bool) -> None:
        self._name = name
        self.setReadOnly(not renamable)
        self.setToolTip(tr("Click to rename the file") if renamable else "")
        self.setFocusPolicy(
            Qt.FocusPolicy.ClickFocus if renamable else Qt.FocusPolicy.NoFocus
        )
        if not self.hasFocus():
            self.setText(name)
            self.setCursorPosition(0)

    def _fit(self, text: str) -> None:
        width = QFontMetrics(self.font()).horizontalAdvance(text) + 18
        self.setFixedWidth(max(40, min(width, _MOST_W)))

    def _finish(self) -> None:
        typed = self.text().strip()
        if self.isReadOnly() or typed == self._name:
            return
        if not typed:
            self.setText(self._name)
            return
        self.renamed.emit(typed)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.setText(self._name)
            self.clearFocus()
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.clearFocus()
        else:
            super().keyPressEvent(event)
            return
        event.accept()
