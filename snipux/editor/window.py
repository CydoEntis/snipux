"""The window: which pages there are, and which one is showing."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QStackedWidget,
    QWidget,
)

from .. import setup_desktop
from ..design import tokens
from ..player import PlayerWindow
from ..winchrome import EmptyState, WinWindow, TitleBarButton, ui_font
from . import renaming
from .files import FILE_FILTER, Page, Unopenable, open_page, same_file, saved_captures
from .metrics import PAGE_MIN_W, SIDEBAR_W, WINDOW_MIN_H
from .sidebar import Sidebar
from .titlename import NameEdit, TypeMark
from ..i18n import ntr, tr

_SIDE = "#131417"


class EditorWindow(WinWindow):
    """One window over every open screenshot and recording."""

    exported = Signal(str)
    # A page has closed and nothing in this window holds it any more.
    pageClosed = Signal()

    def __init__(
        self,
        *,
        recent: Callable[[], list[Path]] = saved_captures,
        parent: QWidget | None = None,
    ):
        metric = tokens.WinMetric
        super().__init__(
            "Snipux",
            size=(metric.REVIEW_W + SIDEBAR_W, metric.REVIEW_H),
            parent=parent,
            show_footer=False,
        )
        self._pages: list[Page] = []
        # Closed, and still to be let go of.
        self._closing: list[Page] = []
        # Timers of this window's own, not `QTimer.singleShot`: one of those
        # outlives the window, and calls into it once it is gone.
        self._scroll_timer = self._after_this_event(self._scroll_to_current)
        self._release_timer = self._after_this_event(self._release_closed_pages)
        self._build_title_extras()
        self._build_body(recent)
        self.setAcceptDrops(True)
        self.setMinimumSize(PAGE_MIN_W + SIDEBAR_W, WINDOW_MIN_H)
        self._set_sidebar_open(setup_desktop.load_editor_sidebar())
        self._rebuild_tiles()
        self._show(None)

    def _after_this_event(self, slot: Callable[[], None]) -> QTimer:
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(0)
        timer.timeout.connect(slot)
        return timer

    # -- construction -----------------------------------------------------

    def _build_title_extras(self) -> None:
        row = self.title_bar.layout()
        self.sidebar_button = TitleBarButton("panel")
        self.sidebar_button.clicked.connect(self._toggle_sidebar)
        row.insertWidget(0, self.sidebar_button)
        # In place of the app's mark and the plain title.
        self.type_mark = TypeMark()
        self.name_edit = NameEdit()
        self.name_edit.renamed.connect(self._rename_current)
        at = row.indexOf(self.title_mark)
        row.insertWidget(at, self.type_mark)
        row.insertWidget(at + 1, self.name_edit)
        self.title_mark.hide()
        self.title_label.hide()
        self.title_detail.setFont(ui_font(12, 400))

    def _rename_current(self, typed: str) -> None:
        page = self.current_page
        try:
            renaming.rename(page, typed)
        except renaming.CannotRename as reason:
            QMessageBox.warning(self, tr("Could not rename the file"), str(reason))
        self.name_edit.clearFocus()
        self._rebuild_tiles()
        self._sync_title()

    def _build_body(self, recent: Callable[[], list[Path]]) -> None:
        row = QHBoxLayout(self.body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.sidebar = Sidebar(recent)
        self.sidebar.open_button.clicked.connect(self.choose_file)
        self.sidebar.pagePicked.connect(self._show)
        self.sidebar.pageCloseRequested.connect(self.close_page)
        self.sidebar.recentPicked.connect(self.open_path)
        self.sidebar.widthChanged.connect(self._fit_sidebar)
        row.addWidget(self.sidebar)

        self._stack = QStackedWidget()
        self.home = EmptyState(
            "image",
            tr("Open a screenshot or a recording"),
            tr("Mark up or blur a screenshot. Trim a recording and export it."),
        )
        self.home.openRequested.connect(self.choose_file)
        self._stack.addWidget(self.home)
        row.addWidget(self._stack, 1)

    # -- the pages ----------------------------------------------------------

    @property
    def pages(self) -> list[Page]:
        """What is open, in the order it was opened."""
        return list(self._pages)

    @property
    def current_page(self) -> Page | None:
        shown = self._stack.currentWidget()
        return None if shown is self.home else shown

    def add(self, page: Page) -> None:
        """Take `page` in, and show it."""
        self._pages.append(page)
        page.embed(self._stack)
        self._stack.addWidget(page)
        page.documentChanged.connect(self._sync_documents)
        page.openFileRequested.connect(self.choose_file)
        # Bound methods and `sender()`, for the reason `FileTile` gives.
        page.closed.connect(self._on_page_closed)
        if isinstance(page, PlayerWindow):
            page.exported.connect(self.exported)
            page.pictureReady.connect(self._on_picture)
        self._rebuild_tiles()
        self._show(page)

    def page_for(self, path: Path) -> Page | None:
        return next((p for p in self._pages if same_file(p.document_path, path)), None)

    def show_open(self, path: Path) -> bool:
        """Show the page that already has `path` open, if one does. Opening
        it again would put two editors over one file, each able to save over
        the other.
        """
        page = self.page_for(path)
        if page is not None:
            self._show(page)
        return page is not None

    def open_path(self, path: Path) -> None:
        """Open `path` beside whatever is already open: Open…, a drop, or a
        click on something recent."""
        if self.show_open(path):
            return
        if not path.is_file():
            self._refuse(path, tr("There is no file there any more."))
            self.refresh_recent()
            return
        try:
            page = open_page(path)
        except Unopenable as reason:
            self._refuse(path, str(reason))
            return
        self.add(page)

    def _refuse(self, path: Path, reason: str) -> None:
        QMessageBox.warning(self, tr("Could not open file"), f"{path.name}: {reason}")

    def choose_file(self) -> None:
        page = self.current_page
        if page is not None and page.document_path is not None:
            folder = page.document_path.parent
        elif isinstance(page, PlayerWindow):
            folder = setup_desktop.load_recording_folder()
        else:
            folder = setup_desktop.load_save_folder()
        chosen, _ = QFileDialog.getOpenFileName(
            self, tr("Open a screenshot or a recording"), str(folder), FILE_FILTER
        )
        if chosen:
            self.open_path(Path(chosen))

    def _show(self, page: Page | None) -> None:
        leaving = self.current_page
        if leaving is not page and isinstance(leaving, PlayerWindow):
            # A recording nobody is looking at should not go on playing its
            # sound. Told here rather than by its own `hideEvent`, which Qt
            # also sends to a page Python has half taken apart.
            leaving.pause()
        self._stack.setCurrentWidget(page if page is not None else self.home)
        if page is not None:
            page.setFocus()
        self.sidebar.check(page)
        if page is not None:
            # Once the layout has placed a tile added this instant.
            self._scroll_timer.start()
        self._sync_title()
        # The footer band is this window's to paint, and home has none.
        self.update()

    def _scroll_to_current(self) -> None:
        self.sidebar.scroll_to(self.current_page)

    def _step(self, by: int) -> None:
        if not self._pages:
            return
        page = self.current_page
        at = self._pages.index(page) if page in self._pages else -1 if by > 0 else 0
        self._show(self._pages[(at + by) % len(self._pages)])

    def close_page(self, page: Page) -> bool:
        """Close one file, asking first if there is work to lose."""
        if page.has_unsaved_work:
            # The question is about this file, so it should be in view.
            self._show(page)
        return page.close()

    def _on_page_closed(self) -> None:
        page = self.sender()
        if page not in self._pages:
            return
        at = self._pages.index(page)
        showing = page is self.current_page
        self._pages.remove(page)
        self.sidebar.forget(page)
        self._rebuild_tiles()
        if showing:
            self._show(self._pages[min(at, len(self._pages) - 1)] if self._pages else None)
        # Not now: this is inside the page's own `closeEvent`.
        self._closing.append(page)
        self._release_timer.start()

    def _release_closed_pages(self) -> None:
        if not self._closing:
            return
        for page in self._closing:
            self._stack.removeWidget(page)
            # Parentless, the page is Python's again, and the collector can
            # free it and the picture it holds. `deleteLater()` would strand
            # the Python half -- see `app._release_closed`.
            page.setParent(None)
        self._closing.clear()
        self.pageClosed.emit()

    # -- the strip ------------------------------------------------------------

    def refresh_recent(self) -> None:
        """Something was saved, exported or deleted since the strip was built."""
        self._rebuild_tiles()

    def _rebuild_tiles(self) -> None:
        self.sidebar.rebuild(self._pages)
        self._sync_documents()

    def _on_picture(self) -> None:
        self.sidebar.show_picture(self.sender())

    def _sync_documents(self) -> None:
        self.sidebar.sync()
        self._sync_title()

    def _sync_title(self) -> None:
        page = self.current_page
        title = page.windowTitle() if page is not None else "Snipux"
        self.set_title(title)
        self.set_detail(page.title_detail.text() if page is not None else "")
        self.type_mark.setVisible(page is not None)
        self.type_mark.show_kind(isinstance(page, PlayerWindow))
        self.name_edit.show_name(
            title, renamable=page is not None and renaming.can_rename(page)
        )

    def _toggle_sidebar(self) -> None:
        open_ = self.sidebar.isHidden()
        self._set_sidebar_open(open_)
        setup_desktop.save_editor_sidebar(open_)

    def _set_sidebar_open(self, open_: bool) -> None:
        self.sidebar.setVisible(open_)
        self.sidebar_button.setToolTip(
            tr("Hide the file list") if open_ else tr("Show the file list")
        )
        self._fit_sidebar()

    def _fit_sidebar(self) -> None:
        shown = 0 if self.sidebar.isHidden() else self.sidebar.width()
        self.setMinimumWidth(PAGE_MIN_W + shown)
        self.update()

    # -- painting -------------------------------------------------------------

    def _paint_bands(self, painter: QPainter) -> None:
        metric, win = tokens.WinMetric, tokens.Win
        left = 0 if self.sidebar.isHidden() else self.sidebar.width()
        if left:
            painter.fillRect(
                0, metric.TITLEBAR_H, left, self.height() - metric.TITLEBAR_H,
                QColor(_SIDE),
            )
        page = self.current_page
        if page is not None and page.footer is not None:
            height = page.footer.maximumHeight()
            top = self.height() - height
            painter.fillRect(left, top, self.width() - left, height, QColor(win.CHROME_BG))
            painter.setPen(QColor(win.SEPARATOR))
            painter.drawLine(left, top, self.width(), top)
        if left:
            painter.setPen(QColor(win.SEPARATOR))
            painter.drawLine(left - 1, metric.TITLEBAR_H, left - 1, self.height())

    # -- events -----------------------------------------------------------------

    def keyPressEvent(self, event) -> None:
        """What no page wanted, which is where an ignored key comes next."""
        if event.matches(QKeySequence.StandardKey.Open):
            self.choose_file()
        elif event.matches(QKeySequence.StandardKey.Close):
            page = self.current_page
            if page is not None:
                self.close_page(page)
            else:
                self.close()
        elif event.matches(QKeySequence.StandardKey.NextChild):
            self._step(1)
        elif event.matches(QKeySequence.StandardKey.PreviousChild):
            self._step(-1)
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event) -> None:
        if any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()
            self.home.set_drag_active(True)

    def dragLeaveEvent(self, event) -> None:
        self.home.set_drag_active(False)

    def dropEvent(self, event) -> None:
        self.home.set_drag_active(False)
        paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
        if not paths:
            return
        event.acceptProposedAction()
        for path in paths:
            self.open_path(path)

    def closeEvent(self, event) -> None:
        """Close every file, asking once however many have work to lose."""
        unsaved = [page for page in self._pages if page.has_unsaved_work]
        if len(unsaved) == 1:
            if not self.close_page(unsaved[0]):
                event.ignore()
                return
        elif unsaved:
            if not self._confirm_discard(unsaved):
                event.ignore()
                return
            for page in unsaved:
                page.discard_unsaved_work()
        for page in self.pages:
            page.close()
        self._release_closed_pages()
        super().closeEvent(event)

    def _confirm_discard(self, unsaved: list[Page]) -> bool:
        names = "\n".join(page.windowTitle() for page in unsaved)
        answer = QMessageBox.question(
            self,
            tr("Discard changes?"),
            ntr(
                "{n} file has changes that are not saved:\n\n{names}\n\nDiscard them?",
                "{n} files have changes that are not saved:\n\n{names}\n\nDiscard them all?",
                len(unsaved), names=names,
            ),
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard
