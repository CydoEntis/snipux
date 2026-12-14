"""A name, a line of what it is for, the text to copy, and a Copy button."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ....i18n import tr
from ... import kit

_COPIED_MS = 1500


class CopyBlock(QWidget):
    def __init__(self, name: str, note: str, text: str):
        super().__init__()
        self.text = text
        column = QVBoxLayout(self)
        column.setContentsMargins(16, 12, 16, 14)
        column.setSpacing(6)
        column.addWidget(kit.label(name))
        column.addWidget(kit.description(note))
        self.shown = kit.preview(text)
        self.shown.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column.addWidget(self.shown)
        self.button = kit.Button(tr("Copy"), small=True, name=name)
        self.button.clicked.connect(self.copy)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.button)
        column.addLayout(row)

    def copy(self) -> None:
        QGuiApplication.clipboard().setText(self.text)
        self.button.setText(tr("Copied"))
        QTimer.singleShot(_COPIED_MS, lambda: self.button.setText(tr("Copy")))
