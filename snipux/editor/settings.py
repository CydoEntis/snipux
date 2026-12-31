"""The editor's own settings, in the editor: what the Editor page of Settings
has, without another window."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from ..i18n import tr
from ..settings.pages.editing import EditingPage
from ..settings.writer import Writer


class EditorSettings(QWidget):
    """Never seen as it is: the page draws it, as a panel."""

    # The name of what was written.
    saved = Signal(str)
    allWanted = Signal()
    shut = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.hide()
        self.writer = Writer(parent=self)
        self.problem = ""
        self.page = EditingPage(self.writer)
        self.all_button = QPushButton(tr("All settings"))
        column = QVBoxLayout(self)
        column.addWidget(self.page)
        column.addWidget(self.all_button)
        self.writer.saved.connect(self._on_saved)
        self.writer.failed.connect(self._on_failed)
        self.all_button.clicked.connect(self.allWanted)

    def _on_saved(self, name: str) -> None:
        self.problem = ""
        self.saved.emit(name)

    def _on_failed(self, why: str) -> None:
        self.problem = why

    def close_panel(self) -> None:
        self.writer.flush()
        self.shut.emit()
