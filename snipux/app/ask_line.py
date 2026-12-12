"""The ask request's two ends: `snipux mcp` asking the resident for a snip the
user takes, and the resident answering on the same line once it is over.

The ask is acked as every newer request is, so a resident from before it --
which hangs up on a byte it does not know -- is told apart at once rather
than waited on. After the ack the line stays open, for minutes if the user
takes that long, and the answer is one message ended by `handoff.ASK_END`:
`ASK_TAKEN` and the picture's path (as `os.fsencode` gives it),
`ASK_CANCELLED`, or `ASK_FAILED` and a sentence in UTF-8.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtNetwork import QLocalSocket

from snipux import handoff
from snipux.app.transport import SnipReply

# What became of an ask.
TAKEN = "taken"
CANCELLED = "cancelled"
FAILED = "failed"
# Hung up on without an ack: a resident from before the ask.
OLD = "old"
UNREACHABLE = "unreachable"
# No answer in the time allowed. `Asked.acked` says whether the resident had
# the request at all.
TIMED_OUT = "timed out"

# How long the resident waits for its answer to be on its way, and then for
# the asker to hang up having read it.
_WRITE_TIMEOUT_MS = 1000
_LET_GO_MS = 2000
_CONNECTED = QLocalSocket.LocalSocketState.ConnectedState


@dataclass(frozen=True)
class Asked:
    outcome: str
    path: Path | None = None
    reason: str = ""
    acked: bool = False


class SocketReply(SnipReply):
    """The resident's end: the connection the ask came on, answered once."""

    def __init__(self, connection: QLocalSocket):
        self._connection: QLocalSocket | None = connection

    def taken(self, path: Path) -> None:
        self._send(handoff.ASK_TAKEN + os.fsencode(str(path)))

    def cancelled(self) -> None:
        self._send(handoff.ASK_CANCELLED)

    def failed(self, reason: str) -> None:
        self._send(handoff.ASK_FAILED + reason.encode("utf-8"))

    def _send(self, message: bytes) -> None:
        connection, self._connection = self._connection, None
        # Answered already, or gone with the server as the resident quit.
        if connection is None or not shiboken6.isValid(connection):
            return
        if connection.state() != QLocalSocket.LocalSocketState.ConnectedState:
            # The asker gave up waiting.
            connection.deleteLater()
            return
        connection.write(message + handoff.ASK_END)
        connection.waitForBytesWritten(_WRITE_TIMEOUT_MS)
        # The asker hangs up having read it: hanging up first can throw away,
        # on Windows, what it has not read yet. Both are Qt's own slots, so
        # nothing calls back into Python on a socket being torn down.
        connection.disconnected.connect(connection.deleteLater)
        letting_go = QTimer(connection)
        letting_go.setSingleShot(True)
        letting_go.timeout.connect(connection.deleteLater)
        letting_go.start(_LET_GO_MS)


def wait_for_answer(socket: QLocalSocket, seconds: float) -> Asked:
    """The asker's end, once the ask is sent: what the resident answers within
    `seconds`. The event loop runs meanwhile, so the process that asked goes
    on answering what it is asked."""
    received = bytearray()
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)

    def take() -> None:
        received.extend(socket.readAll().data())
        if received.endswith(handoff.ASK_END) or socket.state() != _CONNECTED:
            loop.quit()

    socket.readyRead.connect(take)
    socket.disconnected.connect(loop.quit)
    deadline.timeout.connect(loop.quit)
    deadline.start(round(seconds * 1000))
    take()
    if not received.endswith(handoff.ASK_END) and socket.state() == _CONNECTED:
        loop.exec()
    deadline.stop()
    socket.readyRead.disconnect(take)
    received.extend(socket.readAll().data())
    hung_up = socket.state() != _CONNECTED
    socket.disconnectFromServer()
    return understood(bytes(received), hung_up=hung_up)


def understood(received: bytes, *, hung_up: bool) -> Asked:
    """What `received` says, the whole of what came before the line went
    quiet or was hung up."""
    if not received.startswith(handoff.ACK):
        return Asked(OLD if hung_up else TIMED_OUT)
    answer = received[len(handoff.ACK):]
    if not answer.endswith(handoff.ASK_END):
        if hung_up:
            return Asked(FAILED, reason="Snipux stopped before the snip was over.", acked=True)
        return Asked(TIMED_OUT, acked=True)
    kind, body = answer[:1], answer[1:-len(handoff.ASK_END)]
    if kind == handoff.ASK_TAKEN and body:
        return Asked(TAKEN, path=Path(os.fsdecode(body)), acked=True)
    if kind == handoff.ASK_CANCELLED:
        return Asked(CANCELLED, acked=True)
    reason = body.decode("utf-8", "replace") or "Snipux could not take the snip."
    return Asked(FAILED, reason=reason, acked=True)
