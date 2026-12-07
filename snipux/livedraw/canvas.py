"""One monitor's clear window, which the marks are drawn in."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QMouseEvent, QPainter, QScreen
from PySide6.QtWidgets import QWidget

from snipux import platform
from snipux.design import tokens
from snipux.i18n import tr
from snipux.marks import extend_stroke
from snipux.shapes import Shape, finalize_mark

from .brush import LIVE_TOOLS, Brush
from .ink import LiveInk
from .painting import paint_live

# The snip's own letters, for the tools there are here.
_TOOL_KEYS = {
    getattr(Qt.Key, f"Key_{letter}"): tool
    for letter, tool in tokens.SHORTCUTS.items()
    if tool in LIVE_TOOLS
}
# 1 for the first swatch, as the bar numbers them.
_COLOUR_KEYS = {
    getattr(Qt.Key, f"Key_{number}"): hex_colour
    for number, (_name, hex_colour) in enumerate(tokens.INK_SWATCHES, 1)
}


class DrawCanvas(QWidget):
    """Over the whole of one monitor, and the only one there: Wayland gives
    no window more than one.

    Coordinates: what Qt hands this window is in its own logical pixels.
    Marks are kept in virtual-desktop logical pixels, `monitor` being where
    this window lies in them, so that one undo and one Clear reach every
    monitor. `monitor` is the one it was built for and never asked back of
    the window: a Wayland client is told nothing of where its windows are.
    """

    finished = Signal()
    # A tool's letter, or a colour's number, was pressed.
    toolKeyed = Signal(str)
    colourKeyed = Signal(str)

    def __init__(self, monitor: QRectF, ink: LiveInk, brush: Brush):
        super().__init__()
        self.monitor = monitor
        self._ink = ink
        self._brush = brush
        self.drawing: Shape | None = None
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle(tr("Snipux drawing"))
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setGeometry(monitor.toRect())

    def show_on(self, screen: QScreen | None) -> None:
        """Fullscreen on `screen`, which is the compositor's to place where
        the client's own position would be ignored; or where it was put,
        with no screen to name (no real monitor matches, as under a test)."""
        if screen is None:
            self.show()
            return
        # `windowHandle()` is None until the native window exists.
        self.winId()
        self.windowHandle().setScreen(screen)
        self.showFullScreen()

    def take_keyboard(self) -> None:
        self.raise_()
        self.activateWindow()
        platform.current.take_keyboard_focus(self)

    def _on_desktop(self, event: QMouseEvent) -> QPointF:
        return event.position() + self.monitor.topLeft()

    # -- Qt ----------------------------------------------------------------

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self.drawing = self._brush.begin(self._on_desktop(event))
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self.drawing is None:
            return
        constrain = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        extend_stroke(self.drawing, self._on_desktop(event), constrain=constrain)
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self.drawing is None:
            return
        drawn, self.drawing = finalize_mark(self.drawing), None
        if drawn is not None:
            self._ink.add(drawn)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.finished.emit()
        elif event.matches(QKeySequence.StandardKey.Undo):
            self._ink.undo()
        elif event.key() in _TOOL_KEYS and not event.modifiers():
            self.toolKeyed.emit(_TOOL_KEYS[event.key()])
        elif event.key() in _COLOUR_KEYS and not event.modifiers():
            self.colourKeyed.emit(_COLOUR_KEYS[event.key()])
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        paint_live(painter, self.rect(), self._ink, self.drawing, self.monitor.topLeft())
        painter.end()
