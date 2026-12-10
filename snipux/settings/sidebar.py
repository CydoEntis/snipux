"""The sidebar: the brand, the search box, a row for each page and the
footer."""

from __future__ import annotations

import os
from typing import Sequence

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from .. import design
from ..i18n import tr
from ..winchrome import ui_font
from . import kit
from .kit import palette
from .status import SaveStatus

_NAV_ICON = 18
_PAD_H = 14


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


class _Mark(QWidget):
    """The accent square with the selection's corners in it."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(palette.accent()))
        painter.drawRoundedRect(QRectF(self.rect()), 7, 7)
        design.paint_icon(painter, "brackets", palette.BG_INPUT, QRectF(5.5, 5.5, 15, 15))
        painter.end()


class Sidebar(QWidget):
    """`pages` are (identifier, name, icon). Views only: the window decides
    what a click means."""

    page_chosen = Signal(str)
    search_changed = Signal(str)
    search_submitted = Signal()
    report_requested = Signal()
    tour_requested = Signal()

    def __init__(self, pages: Sequence[tuple[str, str, str]], *, can_report: bool, can_tour: bool):
        super().__init__()
        self.search = SearchBox()
        self.search.textChanged.connect(self.search_changed)
        self.search.returnPressed.connect(self.search_submitted)
        self.status = SaveStatus()
        column = QVBoxLayout(self)
        column.setContentsMargins(_PAD_H, 6, _PAD_H, 16)
        column.setSpacing(2)
        column.addWidget(_brand())
        column.addSpacing(14)
        column.addWidget(self.search)
        column.addSpacing(14)
        self._add_pages(column, pages)
        column.addStretch()
        column.addWidget(_rule())
        column.addSpacing(10)
        footer = QVBoxLayout()
        footer.setContentsMargins(6, 0, 6, 0)
        footer.setSpacing(2)
        footer.addWidget(self.status)
        footer.addSpacing(6)
        self._add_footer(footer, can_report, can_tour)
        column.addLayout(footer)
        # The design's width, unless a page's name needs more, as a longer
        # language's can.
        widest = max(button.sizeHint().width() for button in self.buttons.values())
        self.setFixedWidth(max(palette.SIDEBAR_W, widest + 2 * _PAD_H))

    def _add_pages(self, column: QVBoxLayout, pages) -> None:
        self.buttons: dict[str, _NavRow] = {}
        for identifier, name, icon_name in pages:
            row = _NavRow(name, icon_name)
            row.clicked.connect(lambda _on=False, chosen=identifier: self.page_chosen.emit(chosen))
            self.buttons[identifier] = row
            column.addWidget(row)

    def _add_footer(self, column: QVBoxLayout, can_report: bool, can_tour: bool) -> None:
        self.version_label = kit.description(version_line())
        self.version_label.setFont(ui_font(12, 400))
        column.addWidget(self.version_label)
        self.report_button = kit.LinkButton(tr("Report a problem…"))
        self.report_button.clicked.connect(self.report_requested)
        self.tour_button = kit.LinkButton(tr("Show the tour"))
        self.tour_button.clicked.connect(self.tour_requested)
        # Hidden with nobody to hand the click to, rather than shown doing
        # nothing.
        self.report_button.setVisible(can_report)
        self.tour_button.setVisible(can_tour)
        for button in (self.report_button, self.tour_button):
            column.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)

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
    row.addWidget(_Mark())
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
    """`Snipux 0.8.2` for the sidebar's footer.

    `SNIPUX_DEMO=1` leaves the number out, so marketing screenshots do not
    date themselves.
    """
    if os.environ.get("SNIPUX_DEMO") == "1":
        return "Snipux"
    from importlib.metadata import PackageNotFoundError, version

    try:
        ours = version("snipux")
    except PackageNotFoundError:
        ours = "dev"
    return f"Snipux {ours}"
