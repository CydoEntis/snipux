"""The sidebar: the brand, the search box, a row for each page and the
footer."""

from __future__ import annotations

import os
from typing import Sequence

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from .. import __version__, design
from ..i18n import tr
from ..updates.versions import shown
from ..winchrome import ui_font
from ..winchrome.titlebar import title_bar_mark_pixmap
from . import kit
from .kit import palette

_NAV_ICON = 18
_PAD_H = 14
_PAD_TOP = 18
_MARK = 28


class SearchBox(QLineEdit):
    """Esc empties it; Enter asks for the first result."""

    def __init__(self):
        super().__init__()
        self.setProperty("kit", "field")
        self.setFont(ui_font(13, 400))
        self.setFixedHeight(palette.CONTROL_H)
        self.setPlaceholderText(tr("Search settings"))
        self.setAccessibleName(tr("Search settings"))
        self.addAction(
            design.icon("search", palette.TEXT_2), QLineEdit.ActionPosition.LeadingPosition
        )

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape and self.text():
            self.clear()
            return
        super().keyPressEvent(event)


class _NavRow(kit.KeyboardFocus, QPushButton):
    def __init__(self, text: str, icon_name: str):
        super().__init__(text.replace("&", "&&"))
        self._icon_name = icon_name
        self.setProperty("kit", "nav")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFont(ui_font(14, 500))
        self.setFixedHeight(38)
        self.setIconSize(QSize(_NAV_ICON, _NAV_ICON))
        self.setAccessibleName(text)
        self.toggled.connect(self.refresh_icon)
        self.refresh_icon()

    def refresh_icon(self) -> None:
        colour = palette.accent() if self.isChecked() else "#8A9099"
        self.setIcon(design.icon(self._icon_name, colour))


class Sidebar(QWidget):
    """`pages` are (identifier, name, icon). Views only: the window decides
    what a click means."""

    page_chosen = Signal(str)
    search_changed = Signal(str)
    search_submitted = Signal()
    update_requested = Signal()

    def __init__(self, pages: Sequence[tuple[str, str, str]]):
        super().__init__()
        self.search = SearchBox()
        self.search.textChanged.connect(self.search_changed)
        self.search.returnPressed.connect(self.search_submitted)
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD_H, _PAD_TOP, _PAD_H, 16)
        column.setSpacing(2)
        column.addWidget(_brand())
        column.addSpacing(14)
        column.addWidget(self.search)
        column.addSpacing(14)
        column.addWidget(self._add_pages(pages), 1)
        column.addSpacing(8)
        column.addWidget(_rule())
        column.addSpacing(10)
        footer = QVBoxLayout()
        footer.setContentsMargins(6, 0, 6, 0)
        footer.setSpacing(2)
        self._add_footer(footer)
        column.addLayout(footer)
        # The design's width, unless a page's name needs more, as a longer
        # language's can.
        widest = max(button.sizeHint().width() for button in self.buttons.values())
        self.setFixedWidth(max(palette.SIDEBAR_W, widest + 2 * _PAD_H))

    def _add_pages(self, pages) -> QScrollArea:
        """In a scroll area, so a short window scrolls the rows rather than
        squeezing the brand and the footer to make room for them."""
        self.buttons: dict[str, _NavRow] = {}
        rows = QWidget()
        rows.setObjectName("navrows")
        column = QVBoxLayout(rows)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        for identifier, name, icon_name in pages:
            row = _NavRow(name, icon_name)
            row.clicked.connect(lambda _on=False, chosen=identifier: self.page_chosen.emit(chosen))
            self.buttons[identifier] = row
            column.addWidget(row)
        column.addStretch()
        scroll = QScrollArea()
        scroll.setWidget(rows)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumHeight(60)
        scroll.setStyleSheet(
            "QScrollArea, #navrows { background: transparent; border: none; }"
        )
        scroll.viewport().setAutoFillBackground(False)
        return scroll

    def _add_footer(self, column: QVBoxLayout) -> None:
        self.update_button = kit.Button(tr("Update now"), small=True, primary=True)
        self.update_button.hide()
        self.update_button.clicked.connect(self.update_requested)
        column.addWidget(self.update_button)
        column.addSpacing(6)
        self.version_label = kit.description(version_line())
        self.version_label.setFont(ui_font(11, 400))
        column.addWidget(self.version_label)

    def show_update(self, version: str, *, busy: bool) -> None:
        """Offer `version`, or nothing where it is empty."""
        if version:
            self.update_button.setToolTip(tr("Update to {version}", version=shown(version)))
        self.update_button.setEnabled(not busy)
        self.update_button.setVisible(bool(version))

    def set_current(self, identifier: str | None) -> None:
        """Highlight one page's row, or none while searching."""
        for each, button in self.buttons.items():
            button.setChecked(each == identifier)

    def restyle(self) -> None:
        for button in self.buttons.values():
            button.refresh_icon()


def _brand() -> QWidget:
    brand = QWidget()
    row = QHBoxLayout(brand)
    row.setContentsMargins(6, 0, 0, 0)
    row.setSpacing(10)
    mark = QLabel()
    mark.setPixmap(title_bar_mark_pixmap(_MARK))
    row.addWidget(mark)
    name = QLabel(tr("Snipux Settings"))
    name.setProperty("kit", "label")
    name.setFont(ui_font(15, 600))
    name.setWordWrap(True)
    row.addWidget(name, 1)
    return brand


def _rule() -> QWidget:
    rule = QWidget()
    rule.setFixedHeight(1)
    rule.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    rule.setStyleSheet(f"background: {palette.LINE_SIDEBAR};")
    return rule


def version_line() -> str:
    """`Snipux 0.8.2` for the sidebar's footer, or `Snipux
    1.17.0-nightly.20261213` for a nightly build.

    `SNIPUX_DEMO=1` leaves the number out, so marketing screenshots do not
    date themselves.
    """
    if os.environ.get("SNIPUX_DEMO") == "1":
        return "Snipux"
    from importlib.metadata import PackageNotFoundError, version

    try:
        ours = version("snipux")
    except PackageNotFoundError:
        # A bundle carries no package metadata, only its own number.
        ours = __version__
    return f"Snipux {shown(ours)}"
