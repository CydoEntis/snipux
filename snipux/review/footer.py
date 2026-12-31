"""The image editor's footer: how it stands on the left, what can be done
with it on the right."""

from __future__ import annotations

from PySide6.QtCore import QPoint
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMenu

from ..annotate import FooterStatus
from ..i18n import tr
from ..winchrome import WinWindow
from ..annotate.splitbutton import SplitButton, footer_button
from .splitbutton import BackdropButton

_HEIGHT = 52
_MENU_CSS = (
    "QMenu { background: #1c1d21; color: #e6e7e9; padding: 5px;"
    " border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 10px; }"
    "QMenu::item { padding: 7px 14px; border-radius: 6px; }"
    "QMenu::item:selected { background: rgba(255, 255, 255, 0.08); }"
    "QMenu::item:disabled { color: #5b5e65; }"
)


class ReviewFooter:
    """Put in `window`'s footer. The window connects what is on it."""

    def __init__(self, window: WinWindow):
        window.footer.setFixedHeight(_HEIGHT)
        self.status = FooterStatus(window.footer_text_width, inline=True)
        window.footer_left.addWidget(self.status)
        self._build_backdrop()
        # Only a window of its own has this: the editor has the one Open….
        self.open_button = footer_button(tr("Open…"), icon="folder")
        self.open_button.setToolTip(tr("Open another file in this window (Ctrl+O)"))
        self.copy_button = footer_button(tr("Copy"), icon="copy")
        self.copy_button.setToolTip(tr("Copy the picture, with what is drawn on it (Ctrl+C)"))
        self._build_save(window)
        for widget in (self.backdrop, self.open_button, self.copy_button, self.save):
            window.footer_right.addWidget(widget)

    def _build_backdrop(self) -> None:
        self.backdrop = BackdropButton(tr("Backdrop"), tr("Backdrop options"))
        self.backdrop_button = self.backdrop.main
        self.backdrop_caret = self.backdrop.caret
        self.backdrop_button.setToolTip(
            tr("Put the picture on a background, with round corners and a shadow")
        )
        self.backdrop.show_ground(None)

    def _build_save(self, window: WinWindow) -> None:
        self.save = SplitButton(tr("Save"), tr("More ways to save"), "accent", "save")
        self.save_button = self.save.main
        self.save_caret = self.save.caret
        self.save_button.setToolTip(tr("Save the picture, with what is drawn on it (Ctrl+S)"))
        self.save_menu = QMenu(window)
        self.save_menu.setStyleSheet(_MENU_CSS)
        self.save_as_action = QAction(tr("Save As…"), self.save_menu)
        self.save_as_action.setShortcut(QKeySequence("Ctrl+Shift+S"))
        self.copy_path_action = QAction(tr("Copy as file path"), self.save_menu)
        self.folder_action = QAction(tr("Show in Folder"), self.save_menu)
        self.save_menu.addActions(
            [self.save_as_action, self.copy_path_action, self.folder_action]
        )
        self.save.menu = self.save_menu
        self.save_caret.clicked.connect(self._open_save_menu)

    def _open_save_menu(self) -> None:
        size = self.save_menu.sizeHint()
        corner = self.save_caret.mapToGlobal(QPoint(self.save_caret.width(), 0))
        self.save_menu.popup(corner - QPoint(size.width(), size.height() + 6))

    def show_backdrop(self, ground: str | None) -> None:
        """`ground` is what the picture is on, or None for nothing."""
        self.backdrop.set_tone("on" if ground else "plain")
        self.backdrop.show_ground(ground)
        self.save_button.setText(tr("Save with backdrop") if ground else tr("Save"))
        self.status.fit()

    def offer(self, has_document: bool, *, has_file: bool) -> None:
        """Grey out what there is nothing to do it to."""
        for widget in (self.backdrop, self.copy_button, self.save):
            widget.setEnabled(has_document)
        self.save_as_action.setEnabled(has_document)
        self.copy_path_action.setEnabled(has_file)
        self.folder_action.setEnabled(has_file)
