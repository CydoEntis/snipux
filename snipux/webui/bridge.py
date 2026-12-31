"""What a page can reach of Snipux."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage


class Bridge(QObject):
    """`scene` going out, and the user coming in."""

    scene = Signal(str)
    pictures = Signal(str)
    # What changes many times a second, without the scene it is a part of.
    live = Signal(str)
    # The mouse went down on a widget that shows through.
    pressed = Signal()
    asked = Signal(str, str, str)
    ready = Signal()

    @Slot()
    def begin(self) -> None:
        self.ready.emit()

    @Slot(str, str, str)
    def act(self, node: str, name: str, value: str) -> None:
        self.asked.emit(node, name, value)


def connect_bridge(page: QWebEnginePage, bridge: Bridge) -> None:
    # The page's own: one that goes before its page takes the process down when
    # the page is closed.
    channel = QWebChannel(page)
    channel.registerObject("snipux", bridge)
    page.setWebChannel(channel)
    # One loaded ahead looked for this channel before there was one.
    page.runJavaScript("window.snipuxConnect?.()")
