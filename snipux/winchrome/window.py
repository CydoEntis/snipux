"""The window itself."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QMouseEvent, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import platform
from ..design import tokens
from .frame import paint_frame
from .resize import EdgeResize, edges_at
from .scrollbar import scrollbar_style
from .titlebar import TitleBar


class WinWindow(QWidget):
    """A frameless window with snipux's own title bar and an optional footer.

    Frameless because the design draws its own chrome; that costs us the
    window manager's drag and its buttons, so both are reimplemented here --
    `title_bar` is draggable, and the three buttons do what their glyphs
    say.

    Subclasses fill `body` (between the title bar and the footer) and
    `footer_left` / `footer_right`. `footer_height` of 0 omits the footer
    entirely, which the review window's own footer layout does not want but
    a future window might.

    A window can also be a page of another (`embed`): the editor window
    holds the image and video editors that way.
    """

    closed = pyqtSignal()
    # The title, the detail beside it, or whether there is unsaved work:
    # what a window this is embedded in shows for it.
    documentChanged = pyqtSignal()
    # Open… pressed on an embedded page. Its host opens files, beside the
    # one this page holds rather than over it.
    openFileRequested = pyqtSignal()

    def __init__(
        self,
        title: str,
        *,
        size: tuple[int, int],
        parent: QWidget | None = None,
        show_footer: bool = True,
    ):
        super().__init__(parent)
        self._drag_origin: QPoint | None = None
        self._embedded = False
        self._edge_resize = EdgeResize()
        self._become_a_window(title, size)
        # Frameless means the window manager gives us no resize borders, so
        # we grow our own. The edges are covered by child widgets -- the
        # title bar owns the top, the footer the bottom, the body the sides
        # -- so this window never sees a mouse event there on its own. An
        # event filter on every descendant is what puts the edges back
        # within reach.
        self.setMouseTracking(True)
        self._watch_for_edges(self)
        self._build_chrome(title, show_footer)

    def _become_a_window(self, title: str, size: tuple[int, int]) -> None:
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window)
        # What the desktop calls this window: the task switcher, a dock, a
        # tiling compositor's own bar. Without it every Snipux window was
        # listed under the program's name alone.
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.resize(*size)
        # A floor, so a window cannot be dragged down to a sliver it can
        # never be got back out of. Subclasses with a real minimum (the
        # player's 980x640) set their own over the top of this.
        self.setMinimumSize(420, 300)
        # Qt gives a new window's focus to the first thing Tab would reach,
        # which is Minimise: Space would minimise it, and its focus ring
        # would be the first thing seen. Tab still goes there from here.
        self.setFocus()
        self.setStyleSheet(scrollbar_style())

    def _build_chrome(self, title: str, show_footer: bool) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.title_bar = self._build_title_bar(title)
        outer.addWidget(self.title_bar)

        self.body = QWidget()
        self.body.setStyleSheet("background: transparent;")
        outer.addWidget(self.body, 1)

        self.footer: QWidget | None = None
        if show_footer:
            self.footer = self._build_footer()
            outer.addWidget(self.footer)

    # -- being a page of another window ----------------------------------

    @property
    def embedded(self) -> bool:
        return self._embedded

    def embed(self, parent: QWidget) -> None:
        """Become a page inside `parent`, whose window supplies the title
        bar, the resize edges, the outline and the drop target. The footer
        stays: what it offers is about the file this page holds.

        Once, and before it is shown. A page is never made a window again.
        """
        self._embedded = True
        # `setParent` with a parent also drops the window flags.
        self.setParent(parent)
        self.title_bar.hide()
        # The floor was a window's; the host has its own, and what this
        # page's layout needs still holds.
        self.setMinimumSize(0, 0)
        self.setAcceptDrops(False)
        # A window takes keys with nothing in it focused; a page has to be
        # able to hold the focus to get them.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    @property
    def has_unsaved_work(self) -> bool:
        return False

    def discard_unsaved_work(self) -> None:
        """The user has said to drop it: closing asks no more."""

    # -- chrome ---------------------------------------------------------

    def _build_title_bar(self, title: str) -> TitleBar:
        bar = TitleBar(title)
        self.title_mark = bar.mark
        self.title_label = bar.label
        self.title_detail = bar.detail
        self.minimise_button = bar.minimise_button
        self.maximise_button = bar.maximise_button
        self.close_button = bar.close_button
        self.minimise_button.clicked.connect(self._minimise)
        self.maximise_button.clicked.connect(self._toggle_maximised)
        self.close_button.clicked.connect(self.close)
        return bar

    def _build_footer(self) -> QWidget:
        metric = tokens.WinMetric
        footer = QWidget()
        footer.setFixedHeight(metric.FOOTER_H)
        footer.setStyleSheet("background: transparent;")
        row = QHBoxLayout(footer)
        row.setContentsMargins(metric.REVIEW_FOOTER_PAD[1], 0, metric.REVIEW_FOOTER_PAD[1], 0)
        row.setSpacing(9)
        self.footer_left = QHBoxLayout()
        self.footer_left.setSpacing(9)
        self.footer_right = QHBoxLayout()
        self.footer_right.setSpacing(9)
        row.addLayout(self.footer_left)
        row.addStretch()
        row.addLayout(self.footer_right)
        return footer

    def footer_text_width(self) -> int:
        """Logical pixels the footer has left for text beside its buttons --
        for eliding to. Asked of the buttons rather than of the label: a
        label is only ever as wide as the text already cut to fit it, so it
        could shrink and never grow back.
        """
        metric = tokens.WinMetric
        pad = 2 * metric.REVIEW_FOOTER_PAD[1]
        # What a button said before its text changed is remembered until the
        # next event loop: the outer layout is told, and this one is not.
        self.footer_right.invalidate()
        # The gaps either side of the stretch between the two groups.
        return max(80, self.width() - pad - 2 * 9 - self.footer_right.sizeHint().width())

    # -- resizing --------------------------------------------------------

    def _watch_for_edges(self, widget: QWidget) -> None:
        """Filter `widget` and everything under it, now and later.

        `ChildAdded` is filtered too, so a widget built after construction
        -- which is most of them, since subclasses fill `body` afterwards --
        is picked up without anyone having to remember to register it.
        """
        widget.installEventFilter(self)
        widget.setMouseTracking(True)
        for child in widget.findChildren(QWidget):
            child.installEventFilter(self)
            child.setMouseTracking(True)

    def eventFilter(self, watched, event) -> bool:
        kind = event.type()
        if kind == QEvent.Type.ChildAdded:
            child = event.child()
            if isinstance(child, QWidget):
                self._watch_for_edges(child)
        elif kind in (
            QEvent.Type.MouseMove,
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
        ):
            if self._handle_edge_event(event):
                return True
        return super().eventFilter(watched, event)

    def _handle_edge_event(self, event) -> bool:
        if self._embedded or self._is_maximised() or self.isFullScreen():
            return False
        return self._edge_resize.handle(self, event)

    # -- what it is called ----------------------------------------------

    def set_title(self, title: str) -> None:
        """The title bar's text and the window's own title, together."""
        self.title_label.setText(title)
        self.setWindowTitle(title)
        self.documentChanged.emit()

    def set_detail(self, detail: str) -> None:
        """The quiet text beside the title."""
        self.title_detail.setText(detail)
        self.documentChanged.emit()

    # -- what the desktop is asked for ------------------------------------

    def showEvent(self, event) -> None:
        if not event.spontaneous() and not self._embedded:
            platform.current.prepare_window(self)
        super().showEvent(event)

    def _minimise(self) -> None:
        if not platform.current.minimise(self):
            self.showMinimized()

    def _toggle_maximised(self) -> None:
        # Asked first: some desktops ignore the request Qt sends, and Qt
        # would go on believing it had been granted.
        if platform.current.toggle_maximised(self):
            self._show_maximised_glyph()
            return
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def changeEvent(self, event) -> None:
        # Driven by the state change rather than the click, so maximising
        # by a double-click, Win+Up or a snap also swaps the glyph.
        if event.type() == QEvent.Type.WindowStateChange:
            self._show_maximised_glyph()
        super().changeEvent(event)

    def _is_maximised(self) -> bool:
        """Qt's answer, unless the platform knows better."""
        known = platform.current.maximised(self)
        return self.isMaximized() if known is None else known

    def _show_maximised_glyph(self) -> None:
        self.title_bar.show_maximised(self._is_maximised())

    # -- frameless drag --------------------------------------------------
    #
    # A frameless window gets none of the window manager's move handling, so
    # the title bar has to do it. Tracked from the press position rather than
    # by deltas so a fast drag cannot accumulate rounding error.

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and not self._embedded
            # The outer few pixels of the title bar are a resize edge, not
            # a drag handle -- checked first, or the top corners could only
            # ever move the window and never resize it.
            and not edges_at(self, event.position().toPoint())
            and event.position().y() <= tokens.WinMetric.TITLEBAR_H
        ):
            # Where a window cannot move itself -- Wayland -- `move()` below
            # is ignored and the title bar dragged nothing. The compositor
            # is the only thing that can, so it is asked.
            handle = self.windowHandle()
            if (
                not platform.current.places_windows()
                and not self._is_maximised()
                and handle is not None
                and handle.startSystemMove()
            ):
                return
            self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_origin is not None and not self._is_maximised():
            self.move(event.globalPosition().toPoint() - self._drag_origin)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    # -- painting --------------------------------------------------------

    def paintEvent(self, event) -> None:
        """Embedded, it paints nothing: its host's outline has to clip these
        bands, and only the host can paint them inside it.
        """
        if not self._embedded:
            paint_frame(self, footer=self.footer is not None, paint_bands=self._paint_bands)

    def _paint_bands(self, painter: QPainter) -> None:
        """Anything else a window fills inside its outline, clipped to it."""

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)
