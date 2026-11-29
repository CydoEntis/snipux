"""The image editor's footer: where the image is, and what can be done
with it."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout

from .. import output
from ..design import tokens
from ..winchrome import AccentButton, SecondaryButton, WinWindow, _mono_font, _ui_font


class ReviewFooter:
    """The status line, the path under it, and the buttons, put in `window`'s
    footer. The window connects them."""

    def __init__(self, window: WinWindow):
        self._room = window.footer_text_width
        self._path = ""
        self._build_text(window)
        self._build_buttons(window)

    def _build_text(self, window: WinWindow) -> None:
        stacked = QVBoxLayout()
        stacked.setSpacing(1)
        stacked.addStretch()
        self.status = QLabel()
        self.status.setFont(_ui_font(12, 500))
        stacked.addWidget(self.status)
        self.path_label = self._path_button()
        stacked.addWidget(self.path_label)
        stacked.addStretch()
        window.footer_left.addLayout(stacked)

    @staticmethod
    def _path_button() -> QPushButton:
        # Clickable, because users go looking for the file: the answer is in
        # the window and it is actionable.
        button = QPushButton()
        button.setFlat(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFont(_mono_font(11.5))
        button.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; text-align: left;"
            f" color: {tokens.Win.TEXT_MUTED}; padding: 0; }}"
            f"QPushButton:hover {{ color: {tokens.Win.TEXT_SECONDARY};"
            " text-decoration: underline; }"
        )
        # The text's own height: a push button's is twice that, which set
        # the two lines apart and the second against the window's edge.
        button.setFixedHeight(QFontMetrics(button.font()).height() + 2)
        # Cut to fit, so it is never what stops the window getting smaller.
        button.setMinimumWidth(1)
        return button

    def _build_buttons(self, window: WinWindow) -> None:
        self.open_button = SecondaryButton("Open…")
        self.open_button.setToolTip("Open another image in this window (Ctrl+O)")
        self.edit_button = SecondaryButton("Edit")
        self.folder_button = SecondaryButton("Show in Folder")
        self.save_button = SecondaryButton("Save")
        self.save_as_button = SecondaryButton("Save As…")
        self.copy_button = AccentButton("Copy")
        for button in (
            self.open_button, self.edit_button, self.folder_button,
            self.save_button, self.save_as_button, self.copy_button,
        ):
            window.footer_right.addWidget(button)

    def offer(self, has_image: bool, saved_path: Path | None) -> None:
        """Grey out everything that acts on an image until one is open."""
        for button in (
            self.edit_button, self.save_button, self.save_as_button, self.copy_button
        ):
            button.setEnabled(has_image)
        self.folder_button.setEnabled(has_image and saved_path is not None)

    def say(self, text: str, colour: str) -> None:
        self.status.setText(text)
        self.status.setStyleSheet(f"color: {colour};")

    def show_path(self, path: Path | None, has_image: bool) -> None:
        self._path = output.display_path(path) if has_image else ""
        self.path_label.setEnabled(path is not None)
        self.fit_path()

    def fit_path(self) -> None:
        """Cut at the front: the end of a path is the filename."""
        self.path_label.setText(
            QFontMetrics(self.path_label.font()).elidedText(
                self._path, Qt.TextElideMode.ElideLeft, self._room()
            )
        )
        self.path_label.setToolTip(self._path)
