"""The editor window: every screenshot and recording opened for editing, in
one place.

A title bar, a strip of what is open and what was saved lately, and beside
it the image editor or the player for whichever of them is picked. Each
file keeps its own `ReviewWindow` or `PlayerWindow`, embedded as a page, so
going from one to another never costs the ink or the trim left on the
first. Those two own everything about editing a file; this owns only which
one is showing.

A view. Nothing here knows about the tray or the capture that a file came
from -- `app.py` hands pages over through `add` and hears back about
exports and closing.
"""

from __future__ import annotations

import datetime
from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import QRect, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFontMetrics,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
)
from PyQt6.QtWidgets import (
    QAbstractButton,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import design, history, setup_desktop
from .design import tokens
from .player import PlayerWindow
from .review import ReviewWindow
from .winchrome import (
    EmptyState,
    SecondaryButton,
    SectionHeading,
    WinWindow,
    _mono_font,
    _TitleBarButton,
    _ui_font,
    open_filter,
)

# Logical pixels, all of it.
SIDEBAR_W = 204
_SIDEBAR_PAD = 12
_TILE_W = SIDEBAR_W - 2 * _SIDEBAR_PAD
_TILE_PAD = 6
_TILE_RADIUS = 9
_THUMB_H = 96
_THUMB_RADIUS = 5
_GLYPH = 22
_DOT = 7
_CLOSE = 22
# The page beside the strip is never narrower than this: below it the
# player's footer buttons run into each other.
_PAGE_MIN_W = 776
_WINDOW_MIN_H = 600

_FILE_FILTER = ";;".join(
    (
        open_filter(
            "Images and recordings",
            tokens.EDITOR_IMAGE_SUFFIXES + tokens.EDITOR_RECORDING_SUFFIXES,
        ),
        open_filter("Images", tokens.EDITOR_IMAGE_SUFFIXES),
        open_filter("Recordings", tokens.EDITOR_RECORDING_SUFFIXES),
    )
)

Page = ReviewWindow | PlayerWindow


def is_recording(path: Path) -> bool:
    return path.suffix.lower() in tokens.EDITOR_RECORDING_SUFFIXES


def saved_captures() -> list[Path]:
    """The Recent list, without the files that have gone since."""
    return [path for path in setup_desktop.load_recent_captures() if path.exists()]


def _same_file(first: Path | None, second: Path | None) -> bool:
    if first is None or second is None:
        return False
    return first.absolute() == second.absolute()


class FileTile(QAbstractButton):
    """One file in the strip: its picture, its name, and a line beneath.

    Painted rather than built from labels, because the name has to elide in
    the middle -- the end of a capture's name is its time, which is the
    part that tells two of them apart.
    """

    # Each carries the tile itself, so a listener can be a bound method. A
    # lambda holding the page the tile stands for, kept by the tile, is a
    # cycle Python cannot see into, and the page would never be freed.
    picked = pyqtSignal(object)
    closeRequested = pyqtSignal(object)

    def __init__(
        self,
        name: str,
        note: str,
        *,
        path: Path | None = None,
        image: QImage | None = None,
        recording: bool = False,
        closable: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.setText(name)
        self.setAccessibleName(name)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        # Reached by Tab, but a click leaves the keyboard with the page:
        # its letters pick tools and its Space plays.
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.path = path
        self.clicked.connect(self._emit_picked)
        self._note = note
        self._recording = recording
        self._unsaved = False
        self._thumbnail: QImage | None = None
        self._name_font = _ui_font(12, 500)
        self._note_font = _mono_font(10.5)
        self.set_thumbnail(image)

        self.close_button: QPushButton | None = None
        if closable:
            button = QPushButton(self)
            button.setIcon(design.icon("close", tokens.Win.TEXT_PRIMARY))
            button.setIconSize(QSize(11, 11))
            button.setFixedSize(_CLOSE, _CLOSE)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip("Close (Ctrl+W)")
            button.setAccessibleName(f"Close {name}")
            button.setStyleSheet(
                f"QPushButton {{ background: {tokens.Win.CHROME_BG}; border: none;"
                f" border-radius: {_CLOSE // 2}px; }}"
                f"QPushButton:hover {{ background: {tokens.Win.CLOSE_HOVER}; }}"
            )
            button.clicked.connect(self._emit_close)
            button.move(_TILE_W - _TILE_PAD - _CLOSE - 5, _TILE_PAD + 5)
            button.hide()
            self.close_button = button

    def _emit_picked(self) -> None:
        self.picked.emit(self)

    def _emit_close(self) -> None:
        self.closeRequested.emit(self)

    @property
    def unsaved(self) -> bool:
        return self._unsaved

    @property
    def has_picture(self) -> bool:
        return self._thumbnail is not None

    @property
    def note(self) -> str:
        return self._note

    def set_unsaved(self, unsaved: bool) -> None:
        if unsaved != self._unsaved:
            self._unsaved = unsaved
            self.update()

    def set_name(self, name: str) -> None:
        if name != self.text():
            self.setText(name)
            self.setAccessibleName(name)
            self.update()

    def set_thumbnail(self, image: QImage | None) -> None:
        if image is None or image.isNull():
            self._thumbnail = None
        else:
            # Device pixels: what the tile paints, times the screen's scale.
            ratio = self.devicePixelRatioF()
            box = QSize(round((_TILE_W - 2 * _TILE_PAD) * ratio), round(_THUMB_H * ratio))
            if image.width() <= box.width() and image.height() <= box.height():
                # A small snip is shown at its own size, not blown up.
                self._thumbnail = image.copy()
            else:
                self._thumbnail = image.scaled(
                    box,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            self._thumbnail.setDevicePixelRatio(ratio)
        self.update()

    def sizeHint(self) -> QSize:
        name = QFontMetrics(self._name_font).height()
        note = QFontMetrics(self._note_font).height()
        return QSize(_TILE_W, _TILE_PAD + _THUMB_H + 6 + name + 1 + note + _TILE_PAD)

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        if self.close_button is not None:
            self.close_button.show()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        if self.close_button is not None:
            self.close_button.hide()

    def paintEvent(self, event) -> None:
        win = tokens.Win
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        frame = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.isChecked():
            painter.setPen(QPen(QColor(tokens.Color.ACCENT), 1))
            painter.setBrush(QColor(win.SELECTED_BG))
            painter.drawRoundedRect(frame, _TILE_RADIUS, _TILE_RADIUS)
        elif self.underMouse() or self.hasFocus():
            painter.setPen(QPen(QColor(win.CONTROL_BORDER_HOVER), 1))
            painter.setBrush(QColor(win.ROW_HOVER))
            painter.drawRoundedRect(frame, _TILE_RADIUS, _TILE_RADIUS)

        well = QRect(_TILE_PAD, _TILE_PAD, self.width() - 2 * _TILE_PAD, _THUMB_H)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(well), _THUMB_RADIUS, _THUMB_RADIUS)
        painter.save()
        painter.setClipPath(clip)
        painter.fillRect(well, QColor(win.WINDOW_BG))
        if self._thumbnail is not None:
            size = self._thumbnail.deviceIndependentSize()
            picture = QRectF(0, 0, size.width(), size.height())
            picture.moveCenter(QRectF(well).center())
            painter.drawImage(picture.topLeft(), self._thumbnail)
        else:
            self._paint_glyph(painter, well)
        painter.restore()
        if self._recording and self._thumbnail is not None:
            # A still of a recording otherwise looks like a screenshot.
            design.icon("camcorder", win.TEXT_PRIMARY).paint(
                painter, QRect(well.left() + 7, well.bottom() - 20, 14, 14)
            )

        text_w = self.width() - 2 * _TILE_PAD - 4
        x = _TILE_PAD + 2
        y = well.bottom() + 1 + 6
        name_metrics = QFontMetrics(self._name_font)
        name_w = text_w - (_DOT + 6 if self._unsaved else 0)
        painter.setFont(self._name_font)
        painter.setPen(QColor(win.TEXT_PRIMARY if self.isChecked() else win.TEXT_BODY))
        painter.drawText(
            QRect(x, y, name_w, name_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            name_metrics.elidedText(self.text(), Qt.TextElideMode.ElideMiddle, name_w),
        )
        if self._unsaved:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(win.WARN_FG))
            painter.drawEllipse(
                QRectF(x + text_w - _DOT, y + (name_metrics.height() - _DOT) / 2, _DOT, _DOT)
            )
        note_metrics = QFontMetrics(self._note_font)
        painter.setFont(self._note_font)
        painter.setPen(QColor(win.TEXT_FAINT))
        painter.drawText(
            QRect(x, y + name_metrics.height() + 1, text_w, note_metrics.height()),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            note_metrics.elidedText(self._note, Qt.TextElideMode.ElideRight, text_w),
        )

    def _paint_glyph(self, painter: QPainter, well: QRect) -> None:
        box = QRect(0, 0, _GLYPH, _GLYPH)
        box.moveCenter(well.center())
        design.icon(
            "camcorder" if self._recording else "image", tokens.Win.TEXT_DISABLED
        ).paint(painter, box)


class EditorWindow(WinWindow):
    """One window over every open screenshot and recording."""

    exported = pyqtSignal(str)
    # A page has closed and nothing in this window holds it any more.
    pageClosed = pyqtSignal()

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
        self._recent = recent
        self._pages: list[Page] = []
        self._page_tiles: dict[Page, FileTile] = {}
        self._recent_tiles: dict[Path, FileTile] = {}
        # Closed, and still to be let go of.
        self._closing: list[Page] = []
        # Timers of this window's own, not `QTimer.singleShot`: one of those
        # outlives the window, and calls into it once it is gone.
        self._scroll_timer = self._after_this_event(self._scroll_to_current)
        self._release_timer = self._after_this_event(self._release_closed_pages)
        self._build_title_extras()
        self._build_body()
        self.setAcceptDrops(True)
        self.setMinimumSize(_PAGE_MIN_W + SIDEBAR_W, _WINDOW_MIN_H)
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
        self.sidebar_button = _TitleBarButton("panel")
        self.sidebar_button.clicked.connect(self._toggle_sidebar)
        row.insertWidget(0, self.sidebar_button)

        self.unsaved_label = QLabel()
        self.unsaved_label.setFont(_ui_font(11, 400))
        self.unsaved_label.setStyleSheet(f"color: {tokens.Win.WARN_FG};")
        # Before the stretch and the three window buttons.
        row.insertWidget(row.count() - 4, self.unsaved_label)

    def _build_body(self) -> None:
        row = QHBoxLayout(self.body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)

        self.sidebar = QWidget()
        self.sidebar.setFixedWidth(SIDEBAR_W)
        self.sidebar.setStyleSheet("background: transparent;")
        column = QVBoxLayout(self.sidebar)
        column.setContentsMargins(0, _SIDEBAR_PAD, 0, 0)
        column.setSpacing(_SIDEBAR_PAD)
        self.open_button = SecondaryButton("Open…")
        self.open_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.open_button.setToolTip("Open a screenshot or a recording (Ctrl+O)")
        self.open_button.clicked.connect(self.choose_file)
        padded = QHBoxLayout()
        padded.setContentsMargins(_SIDEBAR_PAD, 0, _SIDEBAR_PAD, 0)
        padded.addWidget(self.open_button)
        column.addLayout(padded)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setStyleSheet("QScrollArea { background: transparent; }")
        self._scroll.viewport().setStyleSheet("background: transparent;")
        column.addWidget(self._scroll, 1)
        row.addWidget(self.sidebar)

        self._stack = QStackedWidget()
        self.home = EmptyState(
            "image",
            "Open a screenshot or a recording",
            "Mark up or blur a screenshot. Trim a recording and export it.",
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
        return next((p for p in self._pages if _same_file(p.document_path, path)), None)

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
            self._refuse(path, "There is no file there any more.")
            self.refresh_recent()
            return
        if is_recording(path):
            self.add(PlayerWindow(path))
            return
        reader = QImageReader(str(path))
        image = reader.read()
        if image.isNull():
            self._refuse(path, f"Snipux cannot open it: {reader.errorString()}")
            return
        self.add(ReviewWindow(image, saved_path=path))

    def _refuse(self, path: Path, reason: str) -> None:
        QMessageBox.warning(self, "Could not open file", f"{path.name}: {reason}")

    def choose_file(self) -> None:
        page = self.current_page
        if page is not None and page.document_path is not None:
            folder = page.document_path.parent
        elif isinstance(page, PlayerWindow):
            folder = setup_desktop.load_recording_folder()
        else:
            folder = setup_desktop.load_save_folder()
        chosen, _ = QFileDialog.getOpenFileName(
            self, "Open a screenshot or a recording", str(folder), _FILE_FILTER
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
        for owner, tile in self._page_tiles.items():
            tile.setChecked(owner is page)
            if owner is page:
                # Once the layout has placed a tile added this instant.
                self._scroll_timer.start()
        self._sync_title()
        # The footer band is this window's to paint, and home has none.
        self.update()

    def _scroll_to_current(self) -> None:
        tile = self._page_tiles.get(self.current_page)
        if tile is not None:
            self._scroll.ensureWidgetVisible(tile, 0, _SIDEBAR_PAD)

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
        self._page_tiles.pop(page, None)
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
        """Build the strip over again: what is open, then what was saved
        lately and is not. A page's tile is kept, its picture with it."""
        body = QWidget()
        body.setStyleSheet("background: transparent;")
        column = QVBoxLayout(body)
        column.setContentsMargins(_SIDEBAR_PAD, 0, 0, _SIDEBAR_PAD)
        column.setSpacing(6)

        if self._pages:
            column.addWidget(SectionHeading("Open"))
        for page in self._pages:
            tile = self._page_tiles.get(page)
            if tile is None:
                tile = self._tile_for_page(page)
                self._page_tiles[page] = tile
            column.addWidget(tile)

        self._recent_tiles = {}
        recent = [path for path in self._recent() if self.page_for(path) is None]
        if recent:
            if self._pages:
                column.addSpacing(8)
            column.addWidget(SectionHeading("Recent"))
        for path in recent:
            tile = self._tile_for_recent(path)
            self._recent_tiles[path] = tile
            column.addWidget(tile)
        if not recent and not self._pages:
            note = QLabel("What you save with Snipux shows up here.")
            note.setWordWrap(True)
            note.setFont(_ui_font(12, 400))
            note.setStyleSheet(f"color: {tokens.Win.TEXT_NOTE};")
            note.setFixedWidth(_TILE_W)
            column.addWidget(note)
        column.addStretch(1)

        scroll_at = self._scroll.verticalScrollBar().value()
        old = self._scroll.takeWidget()
        # The kept tiles are in `body` by now, so the old one takes only
        # itself and last time's Recent with it.
        self._scroll.setWidget(body)
        self._scroll.verticalScrollBar().setValue(scroll_at)
        if old is not None:
            old.deleteLater()
        self._sync_documents()

    def _tile_for_page(self, page: Page) -> FileTile:
        recording = isinstance(page, PlayerWindow)
        tile = FileTile(
            page.windowTitle(),
            "Recording" if recording else page.title_detail.text(),
            image=page.document_thumbnail(),
            recording=recording,
            closable=True,
        )
        if page.document_path is not None:
            tile.setToolTip(str(page.document_path))
        tile.picked.connect(self._on_tile_picked)
        tile.closeRequested.connect(self._on_tile_close)
        return tile

    def _page_of(self, tile: FileTile) -> Page | None:
        return next((page for page, t in self._page_tiles.items() if t is tile), None)

    def _on_tile_picked(self, tile: FileTile) -> None:
        self._show(self._page_of(tile))

    def _on_tile_close(self, tile: FileTile) -> None:
        page = self._page_of(tile)
        if page is not None:
            self.close_page(page)

    def _on_recent_picked(self, tile: FileTile) -> None:
        self.open_path(tile.path)

    def _tile_for_recent(self, path: Path) -> FileTile:
        try:
            when = history._when(datetime.datetime.fromtimestamp(path.stat().st_mtime))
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

    def _on_picture(self) -> None:
        """A recording's first frame has been decoded."""
        page = self.sender()
        frame = page.document_thumbnail()
        tile = self._page_tiles.get(page)
        if frame is None or tile is None:
            return
        tile.set_thumbnail(frame)
        if page.document_path is not None:
            # So the recording has a face in Recent once it is closed.
            history.remember_thumbnail(page.document_path, frame)

    def _sync_documents(self) -> None:
        for page, tile in self._page_tiles.items():
            tile.set_name(page.windowTitle())
            tile.set_unsaved(page.has_unsaved_work)
            if page.document_path is not None:
                tile.setToolTip(str(page.document_path))
        self._sync_title()

    def _sync_title(self) -> None:
        page = self.current_page
        self.set_title(page.windowTitle() if page is not None else "Snipux")
        self.set_detail(page.title_detail.text() if page is not None else "")
        unsaved = page is not None and page.has_unsaved_work
        self.unsaved_label.setText(
            "" if not unsaved
            else "●  Not exported" if isinstance(page, PlayerWindow)
            else "●  Not saved"
        )

    def _toggle_sidebar(self) -> None:
        open_ = self.sidebar.isHidden()
        self._set_sidebar_open(open_)
        setup_desktop.save_editor_sidebar(open_)

    def _set_sidebar_open(self, open_: bool) -> None:
        self.sidebar.setVisible(open_)
        self.sidebar_button.setToolTip("Hide the file list" if open_ else "Show the file list")
        self.setMinimumWidth(_PAGE_MIN_W + (SIDEBAR_W if open_ else 0))
        self.update()

    # -- painting -------------------------------------------------------------

    def _paint_bands(self, painter: QPainter) -> None:
        metric, win = tokens.WinMetric, tokens.Win
        left = 0
        if not self.sidebar.isHidden():
            left = SIDEBAR_W
            painter.fillRect(
                0, metric.TITLEBAR_H, left, self.height() - metric.TITLEBAR_H,
                QColor(win.CHROME_BG),
            )
        page = self.current_page
        if page is not None and page.footer is not None:
            top = self.height() - metric.FOOTER_H
            painter.fillRect(
                left, top, self.width() - left, metric.FOOTER_H, QColor(win.CHROME_BG)
            )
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
            "Discard changes?",
            f"{len(unsaved)} files have changes that are not saved:\n\n{names}\n\n"
            "Discard them all?",
            QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
        )
        return answer == QMessageBox.StandardButton.Discard
