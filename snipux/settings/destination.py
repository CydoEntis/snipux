"""Where one kind of capture is saved, and what its files are called."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QWidget

from .. import setup_desktop
from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton, mono_font
from .text import mono_field


class Destination(QObject):
    """A folder, a filename pattern, and the path the two make right now.

    `folder_row`, `filename` and `preview` are for the page to place.
    """

    edited = Signal()

    def __init__(
        self,
        folder: Path,
        pattern: str,
        *,
        folder_name: str,
        pattern_name: str,
        dialog_title: str,
        extension: str,
        parent: QObject,
    ):
        super().__init__(parent)
        self._dialog_title = dialog_title
        self._extension = extension
        self.folder = mono_field(str(folder), folder_name, read_only=True)
        self.folder_row = self._build_folder_row(folder_name)
        self.filename = mono_field(pattern, pattern_name)
        self.filename.textChanged.connect(self._refresh)
        self.preview = QLabel()
        self.preview.setFont(mono_font(11.5))
        self.preview.setStyleSheet(f"color: {tokens.Win.PATH_FG};")
        self.preview.setWordWrap(True)
        self._refresh()

    def _build_folder_row(self, folder_name: str) -> QWidget:
        choose = SecondaryButton(tr("Choose…"))
        choose.setAccessibleName(tr("Choose the {folder}", folder=folder_name.lower()))
        choose.clicked.connect(self._choose_folder)
        widget = QWidget()
        row = QHBoxLayout(widget)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.folder, 1)
        row.addWidget(choose)
        return widget

    def append(self, token: str) -> None:
        self.filename.setText(self.filename.text() + token)
        self.edited.emit()

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self.folder.window(), self._dialog_title, self.folder.text()
        )
        if chosen:
            self.folder.setText(chosen)
            self._refresh()
            self.edited.emit()

    def _refresh(self) -> None:
        self.preview.setText(
            setup_desktop.preview_filename(
                self.folder.text(), self.filename.text(), extension=self._extension
            )
        )
        if self.folder.window().isVisible():
            self.edited.emit()
