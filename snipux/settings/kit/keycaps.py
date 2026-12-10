"""A key combination, drawn as keys."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from ...i18n import tr
from ...winchrome import mono_font
from .text import description

# The stored name of a modifier -> what is printed on the key.
_PRINTED = {"Control": "Ctrl"}


class Keycap(QLabel):
    def __init__(self, key: str):
        super().__init__(_PRINTED.get(key, key))
        self.setProperty("kit", "kbd")
        self.setFont(mono_font(12, 500))
        self.setFixedHeight(28)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)


class KeyCombo(QWidget):
    """The keys of an accelerator such as `Control+Alt+S`, or "Not set"."""

    def __init__(self, accelerator: str | None = None):
        super().__init__()
        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(4)
        self.set_keys(accelerator)

    def set_keys(self, accelerator: str | None) -> None:
        while self._row.count():
            widget = self._row.takeAt(0).widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        if accelerator:
            for key in accelerator.split("+"):
                self._row.addWidget(Keycap(key))
        else:
            unset = description(tr("Not set"))
            unset.setWordWrap(False)
            self._row.addWidget(unset)
        self._row.addStretch()
        self.setAccessibleName(accelerator or tr("Not set"))
