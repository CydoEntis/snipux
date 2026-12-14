"""The tour's window: a page at a time, Back, Next and Skip. Views only --
which shortcuts it names is the controller's to find out."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from snipux.design import tokens
from snipux.i18n import tr
from snipux.winchrome import AccentButton, SecondaryButton, WinWindow, ui_font

from .art import PageArt
from .dots import PageDots
from .pages import Page

_WIDTH = 480
_HEIGHT = 452


class TourWindow(WinWindow):
    def __init__(self, pages: list[Page], heading: str = ""):
        super().__init__(heading or tr("Welcome to Snipux"), size=(_WIDTH, _HEIGHT))
        self.pages = pages
        self.index = 0
        # One size, and over in half a minute: nothing to maximise or put away.
        self.maximise_button.hide()
        self.minimise_button.hide()
        self.setFixedSize(_WIDTH, _HEIGHT)
        self._build_body()
        self._build_buttons()
        self._show()

    def _build_body(self) -> None:
        self.art = PageArt()
        self.title = _label(19, 600, tokens.Win.TEXT_PRIMARY)
        self.text = _label(13.5, 400, tokens.Win.TEXT_SECONDARY)
        self.dots = PageDots(len(self.pages))
        dots_row = QHBoxLayout()
        dots_row.addStretch()
        dots_row.addWidget(self.dots)
        dots_row.addStretch()
        column = QVBoxLayout(self.body)
        column.setContentsMargins(22, 20, 22, 16)
        column.setSpacing(0)
        column.addWidget(self.art)
        column.addSpacing(20)
        column.addWidget(self.title)
        column.addSpacing(8)
        column.addWidget(self.text)
        column.addStretch()
        column.addLayout(dots_row)

    def _build_buttons(self) -> None:
        self.skip_button = SecondaryButton(tr("Skip"))
        self.skip_button.clicked.connect(self.close)
        self.footer_left.addWidget(self.skip_button)
        self.back_button = SecondaryButton(tr("Back"))
        self.back_button.clicked.connect(self.previous_page)
        self.next_button = AccentButton(tr("Next"))
        self.next_button.clicked.connect(self.next_page)
        # Outside a dialog a button takes Return only when told to; Next has
        # the focus on every page, so Return is Next, page after page.
        for button in (self.skip_button, self.back_button, self.next_button):
            button.setAutoDefault(True)
        self.footer_right.addWidget(self.back_button)
        self.footer_right.addWidget(self.next_button)

    @property
    def is_last(self) -> bool:
        return self.index == len(self.pages) - 1

    def next_page(self) -> None:
        if self.is_last:
            self.close()
            return
        self.index += 1
        self._show()

    def previous_page(self) -> None:
        if self.index == 0:
            return
        self.index -= 1
        self._show()

    def _show(self) -> None:
        page = self.pages[self.index]
        self.art.show_page(page)
        self.title.setText(page.title)
        self.text.setText(page.text)
        self.dots.show_page(self.index)
        self.back_button.setVisible(self.index > 0)
        # Nothing is left to skip on the last page; Done says the same.
        self.skip_button.setVisible(not self.is_last)
        self.next_button.setText(tr("Done") if self.is_last else tr("Next"))
        self.next_button.setFocus()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key == Qt.Key.Key_Right:
            self.next_page()
        elif key == Qt.Key.Key_Left:
            self.previous_page()
        else:
            super().keyPressEvent(event)

    def _handle_edge_event(self, event) -> bool:
        """There is nothing to resize."""
        return False


def _label(size: float, weight: int, colour: str) -> QLabel:
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour};")
    return label
