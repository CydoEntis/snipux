"""Where exports go: beside each recording, or all in one folder."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget

from .... import output
from ....i18n import tr
from ... import kit


class ExportFolderRow(kit.SettingRow):
    changed = Signal(str)

    def __init__(self, folder: Path | None):
        self.choose = kit.Button(tr("Choose…"), name=tr("Choose the folder for exports"), icon="folder")
        self.beside = kit.Button(
            tr("Reset"), name=tr("Save exports next to the recording again"), icon="undo"
        )
        buttons = QWidget()
        line = QHBoxLayout(buttons)
        line.setContentsMargins(0, 0, 0, 0)
        line.setSpacing(8)
        line.addWidget(self.beside)
        line.addWidget(self.choose)
        super().__init__(tr("Folder for exports"), " ", buttons)
        self.choose.clicked.connect(self._choose)
        self.beside.clicked.connect(lambda: self._change(None))
        self._folder = folder
        self._show()

    def _choose(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self.window(), tr("Save exports to"), str(self._folder or "")
        )
        if chosen:
            self._change(Path(chosen))

    def _change(self, folder: Path | None) -> None:
        self._folder = folder
        self._show()
        self.changed.emit(str(folder or ""))

    def _show(self) -> None:
        said = tr("Next to the recording it is made from.")
        self.set_description(output.display_path(self._folder) if self._folder else said)
        self.beside.setVisible(self._folder is not None)
