"""The page itself, in the helper: shown nowhere, and read back as pictures."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtQuickWidgets import QQuickWidget
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from .. import pages
from ..bridge import Bridge, connect_bridge
from .mark import number_on

_REMEMBERED = 8


class StudioView(QObject):
    ready = Signal()
    asked = Signal(str, str, str)
    # A part's name, and what it looks like now.
    drawn = Signal(int, QImage)
    cursor_changed = Signal(int)
    died = Signal()

    def __init__(self) -> None:
        super().__init__()
        # Where each part was in the last few scenes: a frame may be of one
        # before the last.
        self._places: dict[int, dict[int, QRect]] = {}
        self._given: dict[int, QImage] = {}
        self._reading = False
        self._build_view()

    def _build_view(self) -> None:
        self.view = QWebEngineView()
        self.view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.view.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        # Held: a view does not keep the page it is given.
        self._page = pages.new_page()
        self._page.setParent(self.view)
        self.view.setPage(self._page)
        self._bridge = Bridge(self)
        self._bridge.asked.connect(self.asked, Qt.ConnectionType.QueuedConnection)
        self._bridge.ready.connect(self.ready)
        connect_bridge(self._page, self._bridge)
        self._page.renderProcessTerminated.connect(lambda *_why: self.died.emit())
        self.view.show()
        self._canvas = self.view.findChild(QQuickWidget)
        self._canvas.installEventFilter(self)
        self._canvas.quickWindow().afterRendering.connect(self._on_rendered)

    # -- what it is told -----------------------------------------------------

    def show_scene(
        self, number: int, scene: str, places: dict[int, QRect], size: QSize
    ) -> None:
        if self.view.size() != size:
            # Nothing in a page of another size is where it was.
            self._places.clear()
            self.view.resize(size)
        self._places[number] = places
        while len(self._places) > _REMEMBERED:
            self._places.pop(next(iter(self._places)))
        self._given = {name: each for name, each in self._given.items() if name in places}
        self._bridge.scene.emit(scene)

    def show_pictures(self, fresh: str) -> None:
        self._bridge.pictures.emit(fresh)

    def draw_as_on(self, screen_name: str) -> None:
        """As finely as that screen."""
        for screen in QGuiApplication.screens():
            if screen.name() == screen_name and screen is not self.view.screen():
                self.view.setScreen(screen)
                self.view.move(screen.geometry().topLeft())

    def give_again(self, name: int) -> None:
        """Whoever had the picture of that part let go of it."""
        self._given.pop(name, None)
        self._on_rendered()

    def point(self, event: QEvent) -> None:
        QApplication.sendEvent(self.view.focusProxy() or self._canvas, event)

    # -- its picture ---------------------------------------------------------

    def _on_rendered(self) -> None:
        if not self._reading:
            QTimer.singleShot(0, self._hand_out)

    def _hand_out(self) -> None:
        self._reading = True
        frame = self._canvas.grabFramebuffer()
        self._reading = False
        ratio = frame.devicePixelRatio()
        for name, rect in self._places.get(number_on(frame), {}).items():
            picture = frame.copy(QRect(rect.topLeft() * ratio, rect.size() * ratio))
            picture.setDevicePixelRatio(ratio)
            if self._given.get(name) != picture:
                self._given[name] = picture
                self.drawn.emit(name, picture)

    def eventFilter(self, watched, event) -> bool:
        if event.type() == QEvent.Type.CursorChange:
            self.cursor_changed.emit(self._canvas.cursor().shape().value)
        return False
