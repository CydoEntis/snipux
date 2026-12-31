"""The helper process, which only the resident runs.

It draws what it is told over the socket called NAME, and is gone as soon as
the resident is.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRect, QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import QApplication

from . import mouse, wire
from .view import StudioView

_CONNECT_MS = 5000


class Helper(QObject):
    def __init__(self, socket: QLocalSocket):
        super().__init__()
        self._socket = socket
        self._reader = wire.Reader()
        self._view = view = StudioView()
        view.ready.connect(lambda: self._say({"said": "ready"}))
        view.asked.connect(
            lambda node, name, value: self._say({"said": "asked", "what": [node, name, value]})
        )
        view.drawn.connect(self._on_drawn)
        view.cursor_changed.connect(lambda shape: self._say({"said": "cursor", "shape": shape}))
        view.died.connect(_end)
        socket.readyRead.connect(self._listen)
        socket.disconnected.connect(_end)
        self._listen()

    def _say(self, message: dict, picture: bytes = b"") -> None:
        self._socket.write(wire.framed(message, picture))
        self._socket.flush()

    def _on_drawn(self, name: int, picture: QImage) -> None:
        about, drawn = wire.picture_sent(picture)
        self._say({"said": "drawn", "part": name, **about}, drawn)

    def _listen(self) -> None:
        for message, _picture in self._reader.feed(self._socket.readAll().data()):
            getattr(self, f"_do_{message['do']}")(message)

    def _do_scene(self, message: dict) -> None:
        places = {int(name): QRect(*rect) for name, rect in message["places"].items()}
        self._view.show_scene(
            message["number"], message["scene"], places, QSize(*message["size"])
        )

    def _do_pictures(self, message: dict) -> None:
        self._view.show_pictures(message["fresh"])

    def _do_screen(self, message: dict) -> None:
        self._view.draw_as_on(message["name"])

    def _do_again(self, message: dict) -> None:
        self._view.give_again(message["part"])

    def _do_mouse(self, message: dict) -> None:
        self._view.point(mouse.heard(message))

    def _do_leave(self, message: dict) -> None:
        self._view.point(QEvent(QEvent.Type.Leave))


def _end() -> None:
    """At once: there is nothing here to save, and taking Chromium down
    properly is slower than the next one starts."""
    os._exit(0)


def run(name: str) -> int:
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    socket = QLocalSocket()
    socket.connectToServer(name)
    if not socket.waitForConnected(_CONNECT_MS):
        return 1
    helper = Helper(socket)
    code = app.exec()
    del helper
    return code
