"""Where one kind of capture is saved and what its files are called.
Screenshots and Recording both show it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ... import setup_desktop
from ...design import tokens
from ...i18n import tr
from . import palette
from .buttons import Button, Chip
from .card import Card
from .fields import TextField
from .flow import Flow
from .text import label, preview


class SavingBlock(Card):
    """A folder, a filename pattern with its date chips, and the path the two
    make now. The two signals are the user's changes only."""

    folder_changed = Signal(str)
    pattern_changed = Signal(str)

    def __init__(
        self,
        folder: str | Path,
        pattern: str,
        extension: str,
        *,
        dialog_title: str,
        folder_label: str = "",
        filename_label: str = "",
    ):
        super().__init__()
        self.extension = extension
        self._dialog_title = dialog_title
        folder_label = folder_label or tr("Folder")
        filename_label = filename_label or tr("Filename")
        self.folder = TextField(str(folder), mono=True, name=folder_label)
        self.filename = TextField(pattern, mono=True, name=filename_label)
        self.preview = preview()
        self.choose = Button(tr("Choose…"), icon="folder")
        self.choose.setAccessibleName(
            tr("Choose the {folder}", folder=folder_label.lower())
        )
        self.add(self._build_folder_row(folder_label))
        self.add(self._build_filename_row(filename_label))
        self.choose.clicked.connect(self._choose_folder)
        self.folder.changed.connect(self._folder_edited)
        self.filename.changed.connect(self._pattern_edited)
        self._refresh()

    def _build_folder_row(self, name: str) -> QWidget:
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.folder, 1)
        line.addWidget(self.choose)
        row, column = _row(name)
        column.addLayout(line)
        return row

    def _build_filename_row(self, name: str) -> QWidget:
        self.chips = [Chip(token, meaning) for token, meaning in tokens.FILENAME_TOKENS]
        for chip in self.chips:
            chip.clicked.connect(lambda _on=False, token=chip.token: self.append(token))
        row, column = _row(name)
        column.addWidget(self.filename)
        column.addWidget(Flow(*self.chips))
        column.addWidget(self.preview)
        return row

    def append(self, token: str) -> None:
        self.filename.setText(self.filename.text() + token)
        self._pattern_edited(self.filename.text())

    def set_extension(self, extension: str) -> None:
        """Without the dot: "png", "mp4", "gif"."""
        self.extension = extension
        self._refresh()

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self.window(), self._dialog_title, self.folder.text()
        )
        if chosen:
            self.folder.setText(chosen)
            self._folder_edited(chosen)

    def _folder_edited(self, folder: str) -> None:
        self._refresh()
        self.folder_changed.emit(folder)

    def _pattern_edited(self, pattern: str) -> None:
        self._refresh()
        self.pattern_changed.emit(pattern)

    def _refresh(self) -> None:
        if not self.filename.text().strip():
            self.preview.setText(tr("Give the file a name."))
            return
        self.preview.setText(
            setup_desktop.preview_filename(
                self.folder.text(), self.filename.text(), extension=self.extension
            )
        )


def _row(name: str) -> tuple[QWidget, QVBoxLayout]:
    row = QWidget()
    column = QVBoxLayout(row)
    column.setContentsMargins(
        palette.ROW_PAD_H, palette.ROW_PAD_V, palette.ROW_PAD_H, palette.ROW_PAD_V
    )
    column.setSpacing(10)
    column.addWidget(label(name))
    return row, column
