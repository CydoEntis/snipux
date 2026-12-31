"""The web view over a window, kept in step with the widgets under it."""

from __future__ import annotations

import json
from functools import partial

from PySide6.QtCore import QEvent, QObject, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QRegion
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QWidget
from shiboken6 import Shiboken

from .. import log, platform
from ..i18n import language
from . import pages
from .bridge import Bridge, connect_bridge
from .look import current_look
from .mirror import Mirror
from .moving import move_window, resize_window

# Often enough to look immediate, seldom enough that an animation under the
# page does not have the whole tree read again for every frame of it.
_SOONEST_MS = 40
# How long a page may take to start. A cold disk or a virus scanner makes
# the first one of the day slow, and Qt's look coming up before it is worse
# than waiting: a page that cannot be had at all says so by itself.
_PATIENCE_MS = 20000
# From the page having drawn to that being seen, on a slow machine.
_REACHES_THE_SCREEN_MS = 100
# How long the widgets under a page stay unpainted after that. Windows can
# show a window that has just come up for a few frames without its page.
_STAYS_BARE_MS = 500
# By when a page let go of has freed what it had.
_GONE_MS = 3000

_CHANGES = (
    QEvent.Type.UpdateRequest, QEvent.Type.LayoutRequest, QEvent.Type.Resize,
    QEvent.Type.WindowStateChange, QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate,
)


class Skin(QWebEngineView):
    """Covers `window` and draws it. Widgets the page leaves a hole for
    (`Mirror.holes`) show through and keep their own mouse."""

    # The widgets under it are what is seen from now on.
    fell_back = Signal()
    # There is something of it to be seen.
    drawn = Signal()

    def __init__(self, window: QWidget, scene: str, window_has_the_keys: bool = False):
        super().__init__(window)
        self._window = window
        self._scene = scene
        self._window_has_the_keys = window_has_the_keys
        self._sent = self._sent_live = ""
        self._floating: list[QRect] = []
        self._hidden: set[QWidget] = set()
        self._typing_from: QWidget | None = None
        self._begun = False
        # Whether there is anything of the page on the screen yet.
        self._drawn = False
        # Whether the widgets under it are kept from painting at all.
        self._bare = True
        # Whether the window under it paints nothing either: on Windows its
        # dark ground was seen for a quarter of a second before the page was.
        self._is_clear = True
        self.mirror = Mirror(window)
        # Held: a view does not keep the page it is given.
        self._page = pages.new_page()
        self._page.setParent(self)
        self.setPage(self._page)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        # Blended over the widgets under it, instead of cut out of them.
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        for part in (self, *self.findChildren(QWidget)):
            part.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
            if window_has_the_keys:
                part.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._soon = QTimer(self)
        self._soon.setSingleShot(True)
        self._soon.setInterval(_SOONEST_MS)
        self._soon.timeout.connect(self.refresh)
        self._connect_page()
        window.installEventFilter(self)
        self._cover()
        self._hide_until_drawn()
        self.show()

    def _hide_until_drawn(self) -> None:
        """Nothing is seen first in Qt's look, unless there turns out to be no
        page."""
        self._leave_to_the_page(self._not_yet_seen())
        patience = QTimer(self, singleShot=True, interval=_PATIENCE_MS)
        patience.timeout.connect(self._give_up_waiting)
        patience.start()

    def _not_yet_seen(self) -> list[QWidget]:
        return [each for each in self._window.children() if isinstance(each, QWidget)]

    def _give_up_waiting(self) -> None:
        if not self._drawn:
            self._on_drawn()
            self.fell_back.emit()

    @property
    def is_seen(self) -> bool:
        return self._drawn

    def _on_drawn(self) -> None:
        self._drawn = True
        self.drawn.emit()
        if self._begun:
            QTimer.singleShot(_STAYS_BARE_MS, self, self._let_window_paint)
        else:
            self._let_window_paint()
        if self._begun and not self.mirror.holes:
            QTimer.singleShot(_STAYS_BARE_MS, self, self._let_widgets_paint)
        else:
            self._let_widgets_paint()
        pages.keep_one_ready()

    def _let_window_paint(self) -> None:
        self._is_clear = False
        self._window.update()

    def _let_widgets_paint(self) -> None:
        self._bare = False
        self._leave_to_the_page(self.mirror.unseen if self._begun else [])

    def _connect_page(self) -> None:
        self._bridge = Bridge(self)
        self._bridge.asked.connect(self._act, Qt.ConnectionType.QueuedConnection)
        self._bridge.ready.connect(self._begin)
        connect_bridge(self.page(), self._bridge)
        self.page().renderProcessTerminated.connect(self._fall_back)
        self.page().loadFinished.connect(self._on_loaded)

    def _on_loaded(self, worked: bool) -> None:
        if not worked:
            self._fall_back()

    @property
    def is_drawing(self) -> bool:
        return self._begun and not self.isHidden()

    def _begin(self) -> None:
        self._begun = True
        self._sent = self._sent_live = ""
        self.mirror.pictures.forget()
        self.refresh()

    def _fall_back(self, *_why) -> None:
        """The page died: the widgets under it still work, so show them."""
        self._begun = False
        self._drawn = True
        self._bare = False
        self._let_window_paint()
        self.drawn.emit()
        self._leave_to_the_page([])
        self.hide()
        self.fell_back.emit()

    def let_go(self) -> None:
        """Its window is closed for good. The page goes on the next turn, held
        until then: left to the garbage collector, with the window and
        everything that points at the two, it took the process down."""
        self._begun = False
        self._soon.stop()
        self._window.removeEventFilter(self)
        QTimer.singleShot(0, partial(_delete, self))
        QTimer.singleShot(_GONE_MS, platform.current.give_back_memory)

    # -- keeping in step -------------------------------------------------

    def eventFilter(self, watched, event) -> bool:
        # Nothing of this is left by the time its window goes to the collector.
        window = getattr(self, "_window", None)
        if watched is window and event.type() == QEvent.Type.Paint and self._is_clear:
            return True
        if watched is window and event.type() == QEvent.Type.ChildPolished:
            self._hide_new(event.child())
        if watched is window and event.type() in _CHANGES:
            if event.type() == QEvent.Type.Resize:
                self._cover()
            if self._begun and not self._soon.isActive():
                self._soon.start()
        elif event.type() == QEvent.Type.MouseButtonPress and watched in self.mirror.shown:
            self._bridge.pressed.emit()
        return super().eventFilter(watched, event)

    def _hide_new(self, child: QObject) -> None:
        """Before it is first painted, which is sooner than it is told of."""
        if (self.mirror.covered or self._bare) and isinstance(child, QWidget):
            self._leave_to_the_page([*self._hidden, child])

    def _cover(self) -> None:
        self.setGeometry(self._window.rect())
        self.raise_()

    def refresh(self) -> None:
        """Send the window as it is now, if that is not what was sent."""
        if not self._begun:
            return
        try:
            scene = json.dumps(self._described(), ensure_ascii=False)
        except Exception as error:  # noqa: BLE001 -- the window under it still works
            log.note(f"entis: {type(error).__name__}: {error}")
            self._fall_back()
            return
        fresh = self.mirror.pictures.take_fresh()
        if fresh:
            self._bridge.pictures.emit(json.dumps(fresh))
        live = json.dumps(self.mirror.lively)
        if live != self._sent_live:
            self._sent_live = live
            self._bridge.live.emit(live)
        if scene != self._sent:
            self._sent = scene
            self._bridge.scene.emit(scene)
            self._leave_to_the_page(self._not_yet_seen() if self._bare else self.mirror.unseen)
            self._cut_holes()
            for widget in self.mirror.shown:
                widget.installEventFilter(self)

    def _described(self) -> dict:
        window = self._window
        return {
            "scene": self._scene,
            "title": window.windowTitle(),
            "language": language(),
            "active": window.isActiveWindow(),
            "maximised": window.isMaximized() or window.isFullScreen(),
            "look": current_look(),
            "root": self.mirror.describe(),
        }

    # -- what shows through ----------------------------------------------

    def _cut_holes(self) -> None:
        holes = QRegion()
        for hole in self.mirror.holes:
            holes += QRegion(hole)
        for floating in self._floating:
            holes -= QRegion(floating)
        if holes.isEmpty():
            self.clearMask()
        else:
            self.setMask(QRegion(self.rect()) - holes)

    def _leave_to_the_page(self, widgets: list[QWidget]) -> None:
        """Stop these from painting, by a mask with nothing of them in it.
        Hidden, they would count as closed to the window they are in."""
        gone = QRegion(-2, -2, 1, 1)
        widgets = [widget for widget in widgets if widget is not self]
        for widget in self._hidden - set(widgets):
            if Shiboken.isValid(widget):
                widget.clearMask()
        for widget in set(widgets) - self._hidden:
            widget.setMask(gone)
        self._hidden = set(widgets)

    # -- the user ----------------------------------------------------------

    def _act(self, node: str, name: str, value: str) -> None:
        if node == "window":
            self._act_on_window(name, json.loads(value or "null"))
        else:
            self.mirror.act(node, name, json.loads(value or "null"))
        self.refresh()

    def _act_on_window(self, name: str, value) -> None:
        if name == "drag":
            move_window(self._window)
        elif name == "resize":
            resize_window(self._window, value)
        elif name == "typing":
            self._type(value)
        elif name == "drawn":
            # Drawn is not yet on the screen: shown any sooner, the widgets
            # flash there. One that is seen through the page can not wait.
            QTimer.singleShot(0 if self.mirror.holes else _REACHES_THE_SCREEN_MS, self,
                              self._on_drawn)
        elif name == "broken":
            log.note(f"entis: {value}")
            self._fall_back()
        elif name == "floating":
            self._floating = [QRect(*rect) for rect in value]
            self._cut_holes()

    def _type(self, begins: bool) -> None:
        """A field of the page has the keyboard only while it is typed in.
        Elsewhere the keys are the window's: a letter picks a tool."""
        if not self._window_has_the_keys:
            return
        if begins:
            self._typing_from = QApplication.focusWidget()
            self.setFocus()
        elif self._typing_from is not None and Shiboken.isValid(self._typing_from):
            self._typing_from.setFocus()


def _delete(skin: Skin) -> None:
    if Shiboken.isValid(skin):
        Shiboken.delete(skin)
