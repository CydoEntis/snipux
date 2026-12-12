"""The rail's control that is more than a glyph: the accent finish button
with its arrow."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from snipux.i18n import tr
from snipux.rail import RailButton, style

# A destination -> its glyph.
_FINISH_ICONS = {"Copy": "copy", "Save": "save", "Open": "edit"}
_ICON = 16


def finish_label(destination: str, copies_too: bool) -> str:
    if destination == "Save":
        return tr("Copy and save") if copies_too else tr("Save")
    return tr("Edit") if destination == "Open" else tr("Copy")


class PrimaryAction(QWidget):
    """The accent button and the arrow beside it. The button does what
    Settings says a snip finishes with; the arrow lists the other ways."""

    activated = Signal(str)
    menuRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.button = RailButton(
            "copy", tone="go", corners="left", icon_size=_ICON, parent=self
        )
        self.arrow = RailButton(
            tip=tr("Other ways to finish"), tone="go", chevron="right",
            width=style.Metric.COPY_ARROW_W, corners="right", parent=self,
        )
        self.button.clicked.connect(lambda: self.activated.emit(self.destination))
        self.arrow.clicked.connect(self.menuRequested)
        row.addWidget(self.button)
        row.addWidget(self.arrow)
        self.destination = "Copy"
        self.set_destination("Copy")

    def set_destination(self, destination: str, copies_too: bool = False) -> None:
        self.destination = destination
        label = finish_label(destination, copies_too)
        self.button.set_icon(_FINISH_ICONS.get(destination, "copy"))
        self.button.set_label(label)
        self.button.set_tip(label, "Enter")

    def paintEvent(self, event) -> None:
        pass

    def mousePressEvent(self, event) -> None:
        event.accept()
