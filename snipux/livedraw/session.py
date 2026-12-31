"""Drawing on the screen, from the windows going up to their going away."""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtCore import QObject, QPoint, QRectF, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QScreen

from snipux.flowbars import DrawBar
from snipux.webui import paint_with_entis

from .brush import LIVE_TOOLS, Brush
from .canvas import DrawCanvas
from .ink import LiveInk

# How often a fading mark is repainted: smooth enough for a fade a second
# long, and nothing at all while nothing fades.
_FADE_FRAME_MS = 33
# Between the bar's bottom and the monitor's, in logical pixels.
_BAR_FROM_BOTTOM = 32


class LiveDrawing(QObject):
    """A window over each monitor, one set of marks across all of them, and
    the bar on the monitor the user is at.

    `monitors` and `home` are in virtual-desktop logical pixels; `home` is
    one of `monitors`, and holds the bar and the keyboard.
    """

    closed = Signal()

    def __init__(
        self,
        monitors: list[QRectF],
        home: QRectF,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__()
        self.ink = LiveInk(clock, self)
        self.brush = Brush()
        self.canvases = [DrawCanvas(monitor, self.ink, self.brush) for monitor in monitors]
        self.home = next(
            (canvas for canvas in self.canvases if canvas.monitor == home), self.canvases[0]
        )
        self._closing = False
        self._fade_timer = QTimer(self)
        self._fade_timer.setInterval(_FADE_FRAME_MS)
        self._fade_timer.timeout.connect(self.ink.tick)
        self._build_bar()
        self._connect()

    def _build_bar(self) -> None:
        self.bar = DrawBar(LIVE_TOOLS, self.home)
        paint_with_entis(self.bar, looks_the_same=True)
        self.bar.adjustSize()
        self.bar.show_tool(self.brush.tool)
        self.bar.show_colour(self.brush.colour)
        self._place_bar()

    def _connect(self) -> None:
        self.ink.changed.connect(self._on_ink_changed)
        for canvas in self.canvases:
            canvas.finished.connect(self.close)
            canvas.toolKeyed.connect(self.choose_tool)
            canvas.colourKeyed.connect(self.choose_colour)
        self.bar.doneClicked.connect(self.close)
        self.bar.toolChosen.connect(self.choose_tool)
        self.bar.colourChosen.connect(self.choose_colour)
        self.bar.fadeToggled.connect(self.set_fades)
        self.bar.clearClicked.connect(self.ink.clear)

    def show(self, screen_for: Callable[[QRectF], QScreen | None]) -> None:
        """`screen_for` names the real monitor at a geometry, if any. The
        home window last, so that it is the one with the keyboard."""
        others = [canvas for canvas in self.canvases if canvas is not self.home]
        for canvas in [*others, self.home]:
            canvas.show_on(screen_for(canvas.monitor))
        self.home.take_keyboard()

    def choose_tool(self, tool: str) -> None:
        self.brush.tool = tool
        self.bar.show_tool(tool)

    def choose_colour(self, hex_colour: str) -> None:
        self.brush.colour = hex_colour
        self.bar.show_colour(hex_colour)

    def set_fades(self, fades: bool) -> None:
        self.ink.set_fades(fades)
        self.bar.show_fades(fades)
        self._place_bar()

    def close(self) -> None:
        """Everything drawn goes with the windows: nothing is kept."""
        if self._closing:
            return
        self._closing = True
        self._fade_timer.stop()
        for canvas in self.canvases:
            canvas.close()
            canvas.deleteLater()
        self.closed.emit()

    def _on_ink_changed(self) -> None:
        if self.ink.is_fading():
            if not self._fade_timer.isActive():
                self._fade_timer.start()
        else:
            self._fade_timer.stop()
        for canvas in self.canvases:
            canvas.update()

    def _place_bar(self) -> None:
        """Centred near the bottom of its monitor, in that window's own
        logical pixels; from its left edge on one too narrow for it."""
        size = self.home.monitor.size()
        self.bar.move(QPoint(
            max(0, round((size.width() - self.bar.width()) / 2)),
            max(0, round(size.height() - self.bar.height() - _BAR_FROM_BOTTOM)),
        ))


def screen_at(monitor: QRectF) -> QScreen | None:
    """The real monitor whose geometry is `monitor`, or None where none is,
    as under the offscreen platform tests run on."""
    for screen in QGuiApplication.screens():
        if QRectF(screen.geometry()) == monitor:
            return screen
    return None
