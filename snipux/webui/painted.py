"""A bar, a menu or a card that paints what the studio's page drew of it."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QCursor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget
from shiboken6 import Shiboken

from ..rail import motion, shadow
from . import remembered
from .mirror import Mirror
from .pointing import Pointing
from .studio import the_studio
from .tips import Tips

# How long a part waits for its first picture before it looks as Qt has it:
# with the page there, and with the page still to be started.
_PATIENCE_MS = 600
_COLD_PATIENCE_MS = 2500
# A picture that has not changed for this long is not half way to another.
_SETTLED_MS = 700
# How long a part waits for the window it is in to be painted, at most.
_FIRST_FRAME_MS = 60
_CHANGES = (QEvent.Type.UpdateRequest, QEvent.Type.LayoutRequest)
_NOTHING = QRegion(-2, -2, 1, 1)


class Painted(QWidget):
    """Lies over all of `target`, a child of it, so it moves, fades and is
    kept out of recordings with it. `target` keeps its size, its state and
    its keys; its own painting and that of its children is not seen."""

    def __init__(self, target: QWidget, *, looks_the_same: bool = False):
        """`looks_the_same`: from one use to the next, so its picture is worth
        keeping (`remembered`)."""
        super().__init__(target)
        self._target = target
        self._picture: QImage | None = None
        self._gave_up = False
        self._looks_the_same = looks_the_same
        # What its picture is kept under, as it is now.
        self._name_now = ""
        # Whether the page has drawn it since it was shown.
        self.is_live = False
        # For the window it is in to be seen, before it asks for a picture.
        self._waits = False
        self._masked: list[QWidget] = []
        self._raised: list[QWidget] = []
        self.mirror = Mirror(target)
        # The page's place for it to be dragged by, if it has one.
        self.has_grip = False
        self._pointing = Pointing(self, target)
        self._tips = Tips(self)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._patience = QTimer(self, singleShot=True)
        self._patience.timeout.connect(self.give_up)
        self._settled = QTimer(self, singleShot=True, interval=_SETTLED_MS)
        self._settled.timeout.connect(self._remember)
        shadow.take_away(target)
        target.installEventFilter(self)
        self._studio = the_studio()
        self.name = self._studio.add(self)
        self._cover()
        self.show()
        if target.isVisible():
            self._arrive()

    # -- the studio's side -------------------------------------------------

    def is_on_show(self) -> bool:
        return not self._gave_up and self.isVisible()

    def describe(self) -> dict | None:
        node = self.mirror.describe()
        self.has_grip = bool(node and node.get("grip"))
        if self._looks_the_same and node is not None:
            self._recall(remembered.name_of(self, node))
        if self._picture is not None or self._patience.isActive():
            self._mask_the_rest()
        return node

    def _recall(self, name: str) -> None:
        """What it looked like the last time, until the page is there."""
        if name == self._name_now:
            return
        self._name_now = name
        self._settled.stop()
        if self.is_live:
            self._settled.start()
            return
        picture = remembered.recall(name, like_it=self._picture is None)
        if picture is not None:
            picture.setDevicePixelRatio(self.devicePixelRatioF())
            # It does for as long as the page takes.
            self._patience.stop()
            self._show_picture(picture)

    def _remember(self) -> None:
        # Not with a control lit up under the pointer.
        if self.is_live and self._picture is not None and not self.underMouse():
            remembered.keep(self._name_now, self._picture)

    def act(self, node: str, name: str, value) -> None:
        if name == "point":
            self._tips.point(self.mirror.find(node), value)
        else:
            self.mirror.act(node, name, value)

    def take(self, picture: QImage) -> None:
        """What the page drew of it."""
        if not self.is_on_show() or picture.deviceIndependentSize().toSize() != self.size():
            return
        self.is_live = True
        self._patience.stop()
        if self._looks_the_same:
            self._settled.start()
        self._show_picture(picture)

    def _show_picture(self, picture: QImage) -> None:
        first = self._picture is None
        self._picture = picture
        if first:
            self._mask_the_rest()
            comes_in = getattr(self._target, "comes_in", None)
            if comes_in is not None:
                motion.appear(self._target, comes_in)
        self.update()

    def point_with(self, cursor: QCursor) -> None:
        if not self._pointing.is_the_targets:
            self.setCursor(cursor)

    def give_up(self) -> None:
        """Let Qt's own look be seen."""
        self._gave_up = True
        self.is_live = False
        self._picture = None
        self._settled.stop()
        self._unmask()
        self.hide()
        self._target.update()

    # -- the widget's side -------------------------------------------------

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Nothing of this is left by the time it goes to the collector.
        if getattr(self, "_gave_up", True) or not Shiboken.isValid(self):
            return False
        kind = event.type()
        if kind in _CHANGES:
            self._studio.soon()
        elif kind == QEvent.Type.Paint and self._waits and watched is self._target.window():
            self._waits = False
            self._studio.soon(0)
        if watched is self._target:
            if kind == QEvent.Type.Resize:
                self._cover()
            elif kind == QEvent.Type.Show:
                self._arrive()
            elif kind == QEvent.Type.Hide:
                self._leave()
            return kind == QEvent.Type.Paint and self._has_the_say()
        return False

    def _has_the_say(self) -> bool:
        """Whether the widget's own look is kept back: for a picture of it, or
        for the moment before there is one."""
        return self._picture is not None or self._patience.isActive()

    def _arrive(self) -> None:
        window = self._target.window()
        if window is not self._target:
            window.installEventFilter(self)
        self.raise_()
        self._raised = []
        self._studio.wake()
        # Never a flash of the other look before it.
        self._patience.start(_PATIENCE_MS if self._studio.begun else _COLD_PATIENCE_MS)
        self._mask_the_rest()
        self._studio.give_again(self.name)
        # What is under a bar goes first: the frozen screen is what a shortcut
        # is for. `eventFilter` sees when that was painted.
        self._waits = _is_yet_to_be_seen(window) and window is not self._target
        self._studio.soon(_FIRST_FRAME_MS if self._waits else 0)

    def _leave(self) -> None:
        """What it says when it is next shown may be something else."""
        self._picture = None
        self.is_live = False
        self._name_now = ""
        self._patience.stop()
        self._settled.stop()
        self._studio.leave(self.name)
        self._studio.soon()

    def _cover(self) -> None:
        self.setGeometry(self._target.rect())

    def _mask_the_rest(self) -> None:
        """Leave of the target's own only what the page has no picture of
        (`Mirror.keep`), and that over the cover."""
        for widget in self._target.children():
            if not isinstance(widget, QWidget) or widget is self or widget.isWindow():
                continue
            shown = _region_of(self.mirror.kept, widget)
            widget.setMask(_NOTHING if shown.isEmpty() else shown)
            if widget not in self._masked:
                self._masked.append(widget)
            if not shown.isEmpty() and widget not in self._raised:
                self._raised.append(widget)
                widget.raise_()

    def _unmask(self) -> None:
        for widget in self._masked:
            if Shiboken.isValid(widget):
                widget.clearMask()
        self._masked = []

    # -- Qt ------------------------------------------------------------------

    def event(self, event: QEvent) -> bool:
        return self._pointing.passes_on(event) or super().event(event)

    def paintEvent(self, event) -> None:
        if self._picture is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # At its own size, for the moment it takes to draw the next.
        painter.drawImage(QPoint(0, 0), self._picture)
        painter.end()


def _is_yet_to_be_seen(window: QWidget) -> bool:
    handle = window.windowHandle()
    return handle is None or not handle.isExposed()


def _region_of(kept: list[QWidget], within: QWidget) -> QRegion:
    found = QRegion()
    for widget in kept:
        if widget is within or within.isAncestorOf(widget):
            corner = widget.mapTo(within, QPoint(0, 0))
            found += QRegion(QRect(corner, widget.size()))
    return found
