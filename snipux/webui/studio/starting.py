"""Starting the helper, and talking to it."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import uuid

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ... import handoff, log
from ...design import PACKAGE_DIR
from . import wire

# Chromium on a slow disk, the first time after the computer started.
_PATIENCE_MS = 20_000
# Only Windows has it, and would open a console otherwise.
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class HelperProcess(QObject):
    """The resident's end of it."""

    ready = Signal()
    asked = Signal(str, str, str)
    drawn = Signal(int, QImage)
    cursor_changed = Signal(int)
    died = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._socket: QLocalSocket | None = None
        self._process: subprocess.Popen | None = None
        self._reader = wire.Reader()
        self._over = False
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._server.newConnection.connect(self._on_connected)
        self._patience = QTimer(self, singleShot=True, interval=_PATIENCE_MS)
        self._patience.timeout.connect(self._on_gone)
        self._patience.start()
        name = _a_name()
        if not self._server.listen(name):
            log.note(f"entis: could not listen for the helper: {self._server.errorString()}")
            QTimer.singleShot(0, self._on_gone)
            return
        # Off this thread: Windows takes tens of milliseconds to start a
        # process, and this is while a snip is opening.
        threading.Thread(target=self._start, args=(name,), daemon=True).start()

    def _start(self, name: str) -> None:
        try:
            self._process = subprocess.Popen(
                [*_command(), name], env=_environment(),
                stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW,
            )
        except OSError as error:
            log.note(f"entis: the helper did not start: {error}")

    def say(self, message: dict) -> None:
        if self._socket is not None:
            self._socket.write(wire.framed(message))

    def stop(self) -> None:
        """It ends itself once nobody listens."""
        self._over = True
        self._patience.stop()
        self._server.close()
        if self._socket is not None:
            self._socket.disconnectFromServer()
            self._socket = None
        QTimer.singleShot(_PATIENCE_MS // 4, self._make_sure)

    def _make_sure(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.kill()
            self._process.wait()
        self.deleteLater()

    # -- what it says --------------------------------------------------------

    def _on_connected(self) -> None:
        socket = self._server.nextPendingConnection()
        # One is all there is to be.
        self._server.close()
        self._socket = socket
        socket.readyRead.connect(self._listen)
        socket.disconnected.connect(self._on_gone)
        self._listen()

    def _listen(self) -> None:
        if self._socket is None:
            return
        for message, picture in self._reader.feed(self._socket.readAll().data()):
            if self._over:
                return
            getattr(self, f"_heard_{message['said']}")(message, picture)

    def _heard_ready(self, message: dict, _picture: bytes) -> None:
        self._patience.stop()
        self.ready.emit()

    def _heard_asked(self, message: dict, _picture: bytes) -> None:
        self.asked.emit(*message["what"])

    def _heard_cursor(self, message: dict, _picture: bytes) -> None:
        self.cursor_changed.emit(message["shape"])

    def _heard_drawn(self, message: dict, picture: bytes) -> None:
        self.drawn.emit(message["part"], wire.picture_read(message, picture))

    def _on_gone(self) -> None:
        if not self._over:
            self.stop()
            self.died.emit()


def _a_name() -> str:
    """Beside the resident's own socket, where that is a file."""
    name = f"snipux-studio-{uuid.uuid4().hex[:12]}"
    return os.path.join(os.path.dirname(handoff.SERVER_NAME), name)


def _command() -> list[str]:
    if getattr(sys, "frozen", False):
        # `app.entry` answers it; there is no `-m` in a bundle.
        return [sys.executable, "--studio"]
    return [sys.executable, "-m", __package__]


def _environment() -> dict[str, str]:
    """This process's, a bundle's libraries included: it is the same program.
    A checkout is only found from its own folder without the path."""
    if getattr(sys, "frozen", False):
        return dict(os.environ)
    paths = [str(PACKAGE_DIR.parent), os.environ.get("PYTHONPATH", "")]
    return {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, paths))}
