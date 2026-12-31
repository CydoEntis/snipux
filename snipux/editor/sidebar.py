"""The strip: what is open, and what was saved lately and is not."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from .. import history, setup_desktop
from ..design import tokens
from ..history.poster import Posters
from ..player import PlayerWindow
from ..winchrome import ui_font
from . import describing
from .files import Page, is_recording, same_file
from .header import ALL, VIDEOS, StripHeader
from .metrics import (
    GRID_GAP, GRID_TILE_W, SIDEBAR_PAD, SIDEBAR_W, TILE_W,
)
from .tile import FileTile
from ..i18n import tr


# Recents keeps a hundred; a column of them is for the last few.
_RECENT_TILES = 20
# A picture for each recording in it waits until the window is up and what was
# asked for is open.
_POSTERS_AFTER_MS = 1500
# Smaller is a cell of the filmstrip, too coarse for Recents to show large.
_WORTH_KEEPING_W = 320


class Sidebar(QWidget):
    pagePicked = Signal(object)
    pageCloseRequested = Signal(object)
    recentPicked = Signal(object)

    def __init__(self, recent: Callable[[], list[Path]]):
        super().__init__()
        self._recent = recent
        self._pages: list[Page] = []
        self.page_tiles: dict[Page, FileTile] = {}
        self.recent_tiles: dict[Path, FileTile] = {}
        self.filtered = ALL
        # Read, or being read, by a thread of `_warmup`.
        self._fetched: set[Path] = set()
        self._warmup: history.ThumbnailWarmup | None = None
        self.view = "grid" if setup_desktop.load_editor_grid() else "list"
        self.setStyleSheet("background: transparent;")
        self.setFixedWidth(SIDEBAR_W)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        self.header = StripHeader()
        self.header.filterPicked.connect(self.set_filter)
        self.header.viewPicked.connect(self.set_view)
        self.open_button = self.header.open_button
        column.addWidget(self.header)
        column.addWidget(self._build_scroll(), 1)
        self._show_view()
        self._posters = Posters(self)
        self._posters.made.connect(self._show_pictures)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(_POSTERS_AFTER_MS)
        self._soon.timeout.connect(self._ask_for_posters)

    def _build_scroll(self) -> QScrollArea:
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        return self._scroll

    # -- how it is shown ----------------------------------------------------

    def set_filter(self, filtered: str) -> None:
        self.filtered = filtered
        self.header.show_choices(self.filtered, self.view)
        self.rebuild(self._pages)

    def set_view(self, view: str) -> None:
        if view == self.view:
            return
        self.view = view
        setup_desktop.save_editor_grid(view == "grid")
        self._show_view()
        for tile in self.page_tiles.values():
            tile.set_grid(view == "grid")
        self.rebuild(self._pages)

    def _show_view(self) -> None:
        self.header.show_choices(self.filtered, self.view)

    def _wanted(self, recording: bool) -> bool:
        return self.filtered == ALL or recording == (self.filtered == VIDEOS)

    # -- building it -----------------------------------------------------

    def rebuild(self, pages: list[Page]) -> None:
        """Build the strip over again. A page's tile is kept, its picture
        with it."""
        self._pages = list(pages)
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        column = QVBoxLayout(body)
        column.setContentsMargins(SIDEBAR_PAD, 0, 0, SIDEBAR_PAD)
        column.setSpacing(2)
        self._add_pages(column, pages)
        self._add_recent(column, pages)
        if not self.recent_tiles and not pages:
            column.addWidget(_empty_note())
        column.addStretch(1)
        self._put_in(body)

    def _add_pages(self, column: QVBoxLayout, pages: list[Page]) -> None:
        shown = []
        for page in pages:
            if page not in self.page_tiles:
                self.page_tiles[page] = self._tile_for_page(page)
            tile = self.page_tiles[page]
            if self._wanted(tile.recording):
                shown.append(tile)
        self._add_section(column, tr("Open"), shown)
        # One filtered out stays a tile, just not on show.
        for tile in self.page_tiles.values():
            tile.setVisible(tile in shown)

    def _add_recent(self, column: QVBoxLayout, pages: list[Page]) -> None:
        self.recent_tiles = {}
        recent = [
            path for path in self._recent()
            if self._wanted(is_recording(path))
            and not any(same_file(page.document_path, path) for page in pages)
        ]
        for path in recent[:_RECENT_TILES]:
            self.recent_tiles[path] = self._tile_for_recent(path)
        self._add_section(column, tr("Recent"), list(self.recent_tiles.values()))
        self._fetch_pictures()

    def _add_section(self, column: QVBoxLayout, title: str, tiles: list[FileTile]) -> None:
        if not tiles:
            return
        width = 2 * GRID_TILE_W + GRID_GAP if self.view == "grid" else TILE_W
        column.addWidget(_heading(title, len(tiles), width))
        if self.view == "list":
            for tile in tiles:
                column.addWidget(tile)
            return
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(GRID_GAP)
        for at, tile in enumerate(tiles):
            grid.addWidget(tile, at // 2, at % 2, Qt.AlignmentFlag.AlignLeft)
        grid.setColumnStretch(2, 1)
        column.addLayout(grid)

    def _put_in(self, body: QWidget) -> None:
        scroll_at = self._scroll.verticalScrollBar().value()
        # A kept tile that was not laid out again must not go with the old
        # body.
        for tile in self.page_tiles.values():
            if not body.isAncestorOf(tile):
                tile.setParent(body)
                tile.hide()
        old = self._scroll.takeWidget()
        self._scroll.setWidget(body)
        self._scroll.verticalScrollBar().setValue(scroll_at)
        if old is not None:
            old.deleteLater()

    def _tile_for_page(self, page: Page) -> FileTile:
        recording = isinstance(page, PlayerWindow)
        tile = FileTile(
            page.windowTitle(),
            "",
            image=page.document_thumbnail(),
            recording=recording,
            closable=True,
            grid=self.view == "grid",
        )
        self._describe(page, tile)
        tile.picked.connect(self._on_tile_picked)
        tile.closeRequested.connect(self._on_tile_close)
        return tile

    def _tile_for_recent(self, path: Path) -> FileTile:
        recording = is_recording(path)
        duration = describing.written_down(path) if recording else ""
        tile = FileTile(
            path.name,
            describing.note(describing.when_saved(path), duration),
            path=path,
            image=history.cached_thumbnail(path),
            recording=recording,
            duration=duration,
            grid=self.view == "grid",
        )
        tile.setCheckable(False)
        tile.setToolTip(str(path))
        # Queued, so after the click is over: opening replaces the strip
        # this tile is in, and the tile with it.
        tile.picked.connect(self._on_recent_picked, Qt.ConnectionType.QueuedConnection)
        return tile

    # -- what is clicked -------------------------------------------------

    def _page_of(self, tile: FileTile) -> Page | None:
        return next((page for page, t in self.page_tiles.items() if t is tile), None)

    def _on_tile_picked(self, tile: FileTile) -> None:
        self.pagePicked.emit(self._page_of(tile))

    def _on_tile_close(self, tile: FileTile) -> None:
        page = self._page_of(tile)
        if page is not None:
            self.pageCloseRequested.emit(page)

    def _on_recent_picked(self, tile: FileTile) -> None:
        self.recentPicked.emit(tile.path)

    # -- keeping up ------------------------------------------------------

    def forget(self, page: Page) -> None:
        tile = self.page_tiles.pop(page, None)
        if tile is not None:
            tile.hide()

    def check(self, page: Page | None) -> None:
        for owner, tile in self.page_tiles.items():
            tile.setChecked(owner is page)

    def scroll_to(self, page: Page | None) -> None:
        tile = self.page_tiles.get(page)
        if tile is not None:
            self._scroll.ensureWidgetVisible(tile, 0, SIDEBAR_PAD)

    def sync(self) -> None:
        """Names, unsaved dots, what is said of each and its path."""
        for page, tile in self.page_tiles.items():
            tile.set_name(page.windowTitle())
            tile.set_unsaved(page.has_unsaved_work)
            self._describe(page, tile)

    def _describe(self, page: Page, tile: FileTile) -> None:
        path = page.document_path
        when = describing.when_saved(path) if path is not None else ""
        duration = ""
        if isinstance(page, PlayerWindow):
            duration = describing.clock(page.edit.trim.duration)
        elif not when:
            when = page.title_detail.text()
        tile.set_note(describing.note(when, duration), duration)
        if path is not None:
            tile.setToolTip(str(path))

    def show_picture(self, page: PlayerWindow) -> None:
        """A recording's first frame has been decoded."""
        frame = page.document_thumbnail()
        tile = self.page_tiles.get(page)
        if frame is None or tile is None:
            return
        tile.set_thumbnail(frame)
        if page.document_path is not None and frame.width() >= _WORTH_KEEPING_W:
            # So the recording has a face in Recent once it is closed.
            history.remember_thumbnail(page.document_path, frame)

    # -- pictures for the recent ones --------------------------------------

    def _without_picture(self, *, recordings: bool) -> list[Path]:
        return [
            path for path, tile in self.recent_tiles.items()
            if tile.recording == recordings and not tile.has_picture
        ]

    def _fetch_pictures(self) -> None:
        """Not while the strip is built: a PNG of a 4K screen takes 70 ms to
        read, and there are twenty before the window can be shown."""
        images = [
            path for path in self._without_picture(recordings=False)
            if path not in self._fetched
        ]
        self._fetched.update(images)
        if images:
            self._warmup = history.ThumbnailWarmup(images)
            self._warmup.finished.connect(self._show_pictures)
            self._warmup.start()
        if self._without_picture(recordings=True):
            self._soon.start()

    def _ask_for_posters(self) -> None:
        if self.isVisible():
            self._posters.make(self._without_picture(recordings=True))

    def _show_pictures(self) -> None:
        for path, tile in self.recent_tiles.items():
            if not tile.has_picture:
                tile.set_thumbnail(history.cached_thumbnail(path))
        self.window().update()

    def hideEvent(self, event) -> None:
        self._posters.stop()
        super().hideEvent(event)


def _heading(title: str, count: int, width: int) -> QWidget:
    heading = QWidget()
    row = QHBoxLayout(heading)
    row.setContentsMargins(6, 10, 8, 4)
    for text, colour in ((title, "#8b9099"), (str(count), "#6f747c")):
        label = QLabel(text)
        label.setFont(ui_font(12, 500))
        label.setStyleSheet(f"color: {colour}; background: transparent;")
        row.addWidget(label)
    row.insertStretch(1)
    heading.setFixedWidth(width)
    return heading


def _empty_note() -> QLabel:
    note = QLabel(tr("What you save with Snipux shows up here."))
    note.setWordWrap(True)
    note.setFont(ui_font(12, 400))
    note.setStyleSheet(f"color: {tokens.Win.TEXT_NOTE};")
    note.setFixedWidth(TILE_W)
    return note
