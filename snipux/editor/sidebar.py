"""The strip: Open…, what is open, and what was saved lately and is not."""

from __future__ import annotations

import datetime
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import history
from ..design import tokens
from ..player import PlayerWindow
from ..winchrome import SecondaryButton, SectionHeading, ui_font
from .files import Page, is_recording, same_file
from .metrics import SIDEBAR_PAD, SIDEBAR_W, TILE_W
from .tile import FileTile
from ..i18n import tr


# Recents keeps a hundred; a column of them is for the last few.
_RECENT_TILES = 20

class Sidebar(QWidget):
    pagePicked = Signal(object)
    pageCloseRequested = Signal(object)
    recentPicked = Signal(object)

    def __init__(self, recent: Callable[[], list[Path]]):
        super().__init__()
        self._recent = recent
        self.page_tiles: dict[Page, FileTile] = {}
        self.recent_tiles: dict[Path, FileTile] = {}
        self.setFixedWidth(SIDEBAR_W)
        self.setStyleSheet("background: transparent;")
        column = QVBoxLayout(self)
        column.setContentsMargins(0, SIDEBAR_PAD, 0, 0)
        column.setSpacing(SIDEBAR_PAD)
        self.open_button = SecondaryButton(tr("Open…"))
        self.open_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.open_button.setToolTip(tr("Open a screenshot or a recording (Ctrl+O)"))
        padded = QHBoxLayout()
        padded.setContentsMargins(SIDEBAR_PAD, 0, SIDEBAR_PAD, 0)
        padded.addWidget(self.open_button)
        column.addLayout(padded)
        column.addWidget(self._build_scroll(), 1)

    def _build_scroll(self) -> QScrollArea:
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        return self._scroll

    # -- building it -----------------------------------------------------

    def rebuild(self, pages: list[Page]) -> None:
        """Build the strip over again. A page's tile is kept, its picture
        with it."""
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        column = QVBoxLayout(body)
        column.setContentsMargins(SIDEBAR_PAD, 0, 0, SIDEBAR_PAD)
        column.setSpacing(6)
        self._add_pages(column, pages)
        self._add_recent(column, pages)
        if not self.recent_tiles and not pages:
            column.addWidget(_empty_note())
        column.addStretch(1)
        self._put_in(body)

    def _add_pages(self, column: QVBoxLayout, pages: list[Page]) -> None:
        if pages:
            column.addWidget(SectionHeading(tr("Open")))
        for page in pages:
            if page not in self.page_tiles:
                self.page_tiles[page] = self._tile_for_page(page)
            column.addWidget(self.page_tiles[page])

    def _add_recent(self, column: QVBoxLayout, pages: list[Page]) -> None:
        self.recent_tiles = {}
        recent = [
            path for path in self._recent()[:_RECENT_TILES]
            if not any(same_file(page.document_path, path) for page in pages)
        ]
        if not recent:
            return
        if pages:
            column.addSpacing(8)
        column.addWidget(SectionHeading(tr("Recent")))
        for path in recent:
            self.recent_tiles[path] = tile = self._tile_for_recent(path)
            column.addWidget(tile)

    def _put_in(self, body: QWidget) -> None:
        scroll_at = self._scroll.verticalScrollBar().value()
        old = self._scroll.takeWidget()
        # The kept tiles are in `body` by now, so the old one takes only
        # itself and last time's Recent with it.
        self._scroll.setWidget(body)
        self._scroll.verticalScrollBar().setValue(scroll_at)
        if old is not None:
            old.deleteLater()

    def _tile_for_page(self, page: Page) -> FileTile:
        recording = isinstance(page, PlayerWindow)
        tile = FileTile(
            page.windowTitle(),
            tr("Recording") if recording else page.title_detail.text(),
            image=page.document_thumbnail(),
            recording=recording,
            closable=True,
        )
        if page.document_path is not None:
            tile.setToolTip(str(page.document_path))
        tile.picked.connect(self._on_tile_picked)
        tile.closeRequested.connect(self._on_tile_close)
        return tile

    def _tile_for_recent(self, path: Path) -> FileTile:
        try:
            when = history.when(datetime.datetime.fromtimestamp(path.stat().st_mtime))
        except OSError:
            when = ""
        tile = FileTile(
            path.name,
            when,
            path=path,
            image=history.saved_thumbnail(path),
            recording=is_recording(path),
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
        self.page_tiles.pop(page, None)

    def check(self, page: Page | None) -> None:
        for owner, tile in self.page_tiles.items():
            tile.setChecked(owner is page)

    def scroll_to(self, page: Page | None) -> None:
        tile = self.page_tiles.get(page)
        if tile is not None:
            self._scroll.ensureWidgetVisible(tile, 0, SIDEBAR_PAD)

    def sync(self) -> None:
        """Names, unsaved dots and paths."""
        for page, tile in self.page_tiles.items():
            tile.set_name(page.windowTitle())
            tile.set_unsaved(page.has_unsaved_work)
            if page.document_path is not None:
                tile.setToolTip(str(page.document_path))

    def show_picture(self, page: PlayerWindow) -> None:
        """A recording's first frame has been decoded."""
        frame = page.document_thumbnail()
        tile = self.page_tiles.get(page)
        if frame is None or tile is None:
            return
        tile.set_thumbnail(frame)
        if page.document_path is not None:
            # So the recording has a face in Recent once it is closed.
            history.remember_thumbnail(page.document_path, frame)


def _empty_note() -> QLabel:
    note = QLabel(tr("What you save with Snipux shows up here."))
    note.setWordWrap(True)
    note.setFont(ui_font(12, 400))
    note.setStyleSheet(f"color: {tokens.Win.TEXT_NOTE};")
    note.setFixedWidth(TILE_W)
    return note
