"""The Settings window: a sidebar, and the page chosen in it.

Every change applies at once -- there is no Save and no Cancel. `Writer`
does the writing; the caller's `on_saved(name)` (`app`'s
`_on_settings_saved`) is what rebinds a shortcut or redraws the tray, this
window knowing nothing of either.

Not a modal dialog: the user may well want it open while they test a snip.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPainter
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from ..i18n import tr
from ..winchrome import WinWindow
from . import kit
from .kit import palette
from .page import Page
from .pages import shown_pages
from .results import SearchResults, index_of
from .sidebar import Sidebar
from .status import SaveStatus
from .writer import Writer

_SIZE = (1040, 760)
_MINIMUM = (760, 480)


class SettingsWindow(WinWindow):
    def __init__(
        self,
        *,
        parent: QWidget | None = None,
        config_dir: Path | None = None,
        on_saved: Callable[[str], None] | None = None,
        on_report_problem: Callable[[], None] | None = None,
        on_show_tour: Callable[[], None] | None = None,
        on_check_updates: Callable[[], None] | None = None,
        on_try_lesson: Callable[[str], None] | None = None,
    ):
        super().__init__(
            tr("Snipux Settings"), size=_fitting_the_screen(), parent=parent, show_footer=False
        )
        self.setMinimumSize(*_MINIMUM)
        # The sidebar carries the name; the title bar is for dragging and
        # its buttons. The window keeps its title for the desktop.
        self.title_label.hide()
        self.title_mark.hide()
        self._is_dressed = False
        # Whether the widgets under the page wait for their look.
        self._is_behind = False
        self._on_saved = on_saved
        self.writer = Writer(config_dir, self)
        self.writer.saved.connect(self._saved)
        self._kinds = shown_pages()
        self.sidebar = Sidebar(
            [(page.identifier, page.name, page.icon) for page in self._kinds],
        )
        # `WinWindow` gives the body an unscoped "transparent", which beats
        # the window's sheet for every widget under it.
        self.body.setStyleSheet("")
        self._build_body()
        self._connect_sidebar(on_report_problem, on_show_tour, on_check_updates)
        self._connect_lessons(on_try_lesson)
        self.show_page(self._kinds[0].identifier)
        QGuiApplication.instance().aboutToQuit.connect(self.writer.flush)

    def _build_body(self) -> None:
        row = QHBoxLayout(self.body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.sidebar)
        self._stack = QStackedWidget()
        self.pages: dict[str, Page] = {}
        self._scrolls: dict[str, QScrollArea] = {}
        for kind in self._kinds:
            page = kind(self.writer)
            self.pages[page.identifier] = page
            self._scrolls[page.identifier] = _scrolling(page)
            self._stack.addWidget(self._scrolls[page.identifier])
        self.results = SearchResults(index_of(self._kinds))
        self.results.chosen.connect(self.show_page)
        self._results_scroll = _scrolling(self.results)
        self._stack.addWidget(self._results_scroll)
        # The save tick sits under the page it is about, not in the sidebar.
        pane = QVBoxLayout()
        pane.setContentsMargins(0, 0, 0, 0)
        pane.setSpacing(0)
        pane.addWidget(self._stack, 1)
        self.status = SaveStatus()
        self.writer.failed.connect(self.status.show_failed)
        pane.addWidget(self.status)
        row.addLayout(pane, 1)

    def _connect_sidebar(self, on_report_problem, on_show_tour, on_check_updates) -> None:
        self.sidebar.page_chosen.connect(self.show_page)
        self.sidebar.search_changed.connect(self._search)
        self.sidebar.search_submitted.connect(self.results.open_first)
        help_page = self.pages["help"]
        # A row with nobody to hand its click to is hidden, not shown doing
        # nothing.
        for row, signal, callback in (
            (help_page.tour_row, help_page.tour_requested, on_show_tour),
            (help_page.update_row, help_page.update_requested, on_check_updates),
            (help_page.feedback_row, help_page.report_requested, on_report_problem),
        ):
            row.setVisible(callback is not None)
            if callback is not None:
                signal.connect(callback)

    def _connect_lessons(self, on_try_lesson: Callable[[str], None] | None) -> None:
        help_page = self.pages["help"]
        help_page.page_requested.connect(self._open_from_lesson)
        if on_try_lesson is not None:
            help_page.try_requested.connect(on_try_lesson)

    def _open_from_lesson(self, identifier: str) -> None:
        if identifier in self.pages:
            self.show_page(identifier)
            self.raise_()
            self.activateWindow()

    def show_page(self, identifier: str) -> None:
        """Open a page from its top, leaving any search."""
        self.current_page = identifier
        self.sidebar.search.blockSignals(True)
        self.sidebar.search.clear()
        self.sidebar.search.blockSignals(False)
        self.sidebar.set_current(identifier)
        self._stack.setCurrentWidget(self._scrolls[identifier])
        self._scrolls[identifier].verticalScrollBar().setValue(0)

    def _search(self, query: str) -> None:
        if not query.strip():
            self.sidebar.set_current(self.current_page)
            self._stack.setCurrentWidget(self._scrolls[self.current_page])
            return
        self.results.show_for(query)
        self.sidebar.set_current(None)
        self._stack.setCurrentWidget(self._results_scroll)

    def _saved(self, name: str) -> None:
        # The app first: it is what puts a new accent into effect.
        if self._on_saved is not None:
            self._on_saved(name)
        if name == "accent":
            self._wear_accent()
        self.status.show_saved()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._is_dressed:
            self._is_dressed = True
            self._wear_accent()

    def _wear_accent(self) -> None:
        """Restyling every widget takes a quarter of a second, and nobody
        sees them while the page is drawn over them: that waits until
        somebody does."""
        skin = getattr(self, "entis", None)
        if skin is None or skin.isHidden():
            self.restyle()
            return
        for page in self.pages.values():
            page.restyle()
        self.update()
        if not self._is_behind:
            self._is_behind = True
            skin.fell_back.connect(lambda: self.restyle())

    def restyle(self) -> None:
        """Draw everything in the accent as it is now."""
        self.setStyleSheet(kit.stylesheet())
        self.sidebar.restyle()
        for page in self.pages.values():
            page.restyle()
        self.update()
        for widget in self.findChildren(QWidget):
            widget.update()

    def _paint_bands(self, painter: QPainter) -> None:
        top = self.title_bar.height()
        painter.fillRect(
            0, top, self.width(), self.height() - top, QColor(palette.BG_WINDOW)
        )
        side = self.sidebar.width()
        painter.fillRect(0, top, side, self.height() - top, QColor(palette.BG_SIDEBAR))
        painter.fillRect(side - 1, top, 1, self.height() - top, QColor(palette.LINE_SIDEBAR))

    def closeEvent(self, event) -> None:
        self.writer.flush()
        super().closeEvent(event)


def _fitting_the_screen() -> tuple[int, int]:
    screen = QGuiApplication.primaryScreen()
    if screen is None:
        return _SIZE
    room = screen.availableGeometry()
    return (
        max(_MINIMUM[0], min(_SIZE[0], room.width() - 40)),
        max(_MINIMUM[1], min(_SIZE[1], room.height() - 40)),
    )


def _scrolling(content: QWidget) -> QScrollArea:
    """`content` in the column: at most 720 wide, padded, scrolling."""
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(palette.COLUMN_PAD, 14, palette.COLUMN_PAD, 44)
    content.setMaximumWidth(palette.COLUMN_W)
    row.addWidget(content, 1)
    row.addStretch(0)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    # Pages wrap; a horizontal scrollbar would hide the controls on the right.
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(holder)
    holder.setAutoFillBackground(False)
    scroll.viewport().setAutoFillBackground(False)
    scroll.setStyleSheet("QScrollArea { background: transparent; }")
    return scroll


# `app` imports this name.
SettingsDialog = SettingsWindow
