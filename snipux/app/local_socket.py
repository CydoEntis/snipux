"""The real `Transport`: one `QLocalServer` per user."""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Callable, NamedTuple

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

import snipux
from snipux import handoff
from snipux.app.ask_line import UNREACHABLE, Asked, SocketReply, wait_for_answer
from snipux.app.transport import ClaimError, Delivery, SnipReply, Transport
from snipux.i18n import tr


class _Handlers(NamedTuple):
    """What the resident does for each request a later launch can make."""

    snip: Callable[[], None]
    settings: Callable[[], None]
    open_path: Callable[[Path], None]
    editor: Callable[[str], None]
    history: Callable[[], None] | None = None
    quit: Callable[[], None] | None = None
    record: Callable[[], None] | None = None
    tool: Callable[[str], None] | None = None
    copy: Callable[[Path], None] | None = None
    ask: Callable[[str, SnipReply], None] | None = None


def _cannot_listen_message(server_name: str) -> str:
    """Qt's own reason is "Unknown error 0" whether the folder is missing,
    read-only or too deep, so the message names the place instead."""
    place = handoff.listening_place(server_name)
    message = tr("Snipux can't start: it could not listen at {place}.", place=place)
    folder = os.path.dirname(place)
    if folder:
        message += " " + tr(
            "Check that {folder} exists, can be written to, and has a short"
            " path: a socket's full path must fit in 107 bytes. Snipux uses"
            " $TMPDIR for this when it is set, and $XDG_RUNTIME_DIR when not.",
            folder=folder,
        )
    return message


def _read_until(socket: QLocalSocket, end: bytes, seconds: float) -> bytes:
    """What `socket` sends until `end`, a hang-up, or `seconds` pass."""
    deadline = time.monotonic() + seconds
    # Read first: on Windows the write's own wait can take the answer in.
    received = bytes(socket.readAll().data())
    while not received.endswith(end):
        left_ms = round((deadline - time.monotonic()) * 1000)
        if left_ms <= 0 or not socket.waitForReadyRead(left_ms):
            break
        received += bytes(socket.readAll().data())
    # What came with the hang-up, if it was one.
    return received + bytes(socket.readAll().data())


class QLocalSocketTransport(Transport):
    """Real `Transport`, backed by `QtNetwork`'s `QLocalServer`/
    `QLocalSocket` bound to a well-known name, one per user.

    Not a new dependency: `QtNetwork` ships inside the `PySide6` wheel
    alongside `QtCore`/`QtGui`/`QtWidgets`, the same way capture already
    reaches `QtGui` without declaring it separately.

    The protocol is one byte, or one byte plus a path: `_REQUEST_BYTE` means
    "take a snip", `_RECORD_REQUEST_BYTE` means "open the overlay ready to
    record", `_SETTINGS_REQUEST_BYTE` (SNX-78) means "raise the
    Settings window", `_OPEN_REQUEST_PREFIX` followed by a path (as
    `os.fsencode` gives it) means "open that path", and a connection that
    sends nothing is only asking whether anyone is home.

    That distinction is load-bearing, not ceremony. `try_claim()` probes by
    connecting, so when a bare connection *was* the request, every liveness
    check fired a capture on the resident -- including `--snip`'s own probe
    moments before its real request, which is why one keypress used to
    deliver two. Nothing worse than a duplicate happened only because
    `start_capture` ignores a request while an overlay is already open.
    """

    SERVER_NAME = handoff.SERVER_NAME
    _CONNECT_TIMEOUT_MS = 200
    _REQUEST_BYTE = handoff.SNIP_REQUEST
    _SETTINGS_REQUEST_BYTE = handoff.SETTINGS_REQUEST
    _RECORD_REQUEST_BYTE = handoff.RECORD_REQUEST
    _OPEN_REQUEST_PREFIX = handoff.OPEN_REQUEST_PREFIX
    # For a connection that says nothing: a probe hangs up before it. Long
    # enough that a request which comes while the resident is busy is read
    # before its time is up.
    _READ_TIMEOUT_MS = 2000
    _ACK_WRITE_TIMEOUT_MS = 200
    # Long enough for a resident still starting up. One that runs it down is
    # treated as it always was, and asked for its Settings.
    _VERSION_TIMEOUT_S = 3.0

    def __init__(self, server_name: str = SERVER_NAME):
        self._server_name = server_name
        self._server: QLocalServer | None = None
        self._unanswered: set[QLocalSocket] = set()

    def try_claim(self) -> bool:
        if self._resident() is not None:
            # A live server answered: another instance already owns this
            # name.
            return False

        # No live server answered: become it. A stale socket file left
        # behind by a crashed previous instance persists on disk on Linux
        # after an unclean exit, and would otherwise make every future
        # try_claim() falsely report "already running" forever — so this
        # must run immediately before listen(), not deferred to shutdown,
        # which may never run on a crash.
        QLocalServer.removeServer(self._server_name)
        self._server = QLocalServer()
        if not self._server.listen(self._server_name):
            # Lost a race with another process's try_claim() landing
            # between our probe above and this listen() call — two presses
            # of the same keybinding in quick succession with nothing
            # running hit exactly this race. Whichever of us binds first
            # wins; the loser must report False, not True, or both would go
            # on to become primary and a second tray icon/overlay would
            # start. The winner is listening by now, so it answers.
            self._server = None
            if self._resident() is not None:
                return False
            # Nobody answered, before or after, and nothing here could
            # listen either -- a missing or unwritable temp folder, or a
            # path past a Unix socket's 107 bytes. Reporting False here
            # sent the request to nobody and exited 0: a shortcut that did
            # nothing, with nothing said anywhere.
            raise ClaimError(_cannot_listen_message(self._server_name))
        return True

    def release(self) -> None:
        if self._server is None:
            return
        # close() also removes the socket file, so the next launch does
        # not have to work out that it is stale.
        self._server.close()
        self._server = None

    def _resident(self) -> str | None:
        """The name a resident answers on: its own, or the one 1.4.1 and
        older listen on, which an upgrade leaves running."""
        for name in handoff.addresses(self._server_name):
            probe = QLocalSocket()
            probe.connectToServer(name)
            if probe.waitForConnected(self._CONNECT_TIMEOUT_MS):
                probe.disconnectFromServer()
                return name
        return None

    def _connect(self) -> QLocalSocket | None:
        for name in handoff.addresses(self._server_name):
            socket = QLocalSocket()
            socket.connectToServer(name)
            if socket.waitForConnected(self._CONNECT_TIMEOUT_MS):
                return socket
        return None

    def send_snip_request(self) -> None:
        self._send(self._REQUEST_BYTE)

    def send_record_request(self) -> None:
        self._send(self._RECORD_REQUEST_BYTE)

    def send_settings_request(self) -> None:
        self._send(self._SETTINGS_REQUEST_BYTE)

    def send_open_request(self, path: Path) -> Delivery:
        return self._send_expecting_ack(handoff.ROUTED_OPEN_PREFIX + os.fsencode(str(path)))

    def send_editor_request(self, editor: str) -> Delivery:
        return self._send_expecting_ack(handoff.EDITOR_REQUESTS[editor])

    def send_history_request(self) -> Delivery:
        return self._send_expecting_ack(handoff.HISTORY_REQUEST)

    def send_tool_request(self, tool: str) -> Delivery:
        return self._send_expecting_ack(handoff.TOOL_REQUESTS[tool])

    def send_quit_request(self) -> Delivery:
        return self._send_expecting_ack(handoff.QUIT_REQUEST)

    def send_copy_request(self, path: Path) -> Delivery:
        return self._send_expecting_ack(handoff.COPY_REQUEST_PREFIX + os.fsencode(str(path)))

    def send_ask_request(self, prompt: str, seconds: float) -> Asked:
        """Ask for a snip the user takes, and wait up to `seconds` for it."""
        socket = self._connect()
        if socket is None:
            return Asked(UNREACHABLE)
        socket.write(handoff.ASK_REQUEST_PREFIX + prompt.encode("utf-8"))
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        return wait_for_answer(socket, seconds)

    def ask_version(self) -> str | Delivery:
        """The resident's version, or what kept it from saying: `IGNORED` for
        one from before the question, which hangs up on it."""
        socket = self._connect()
        if socket is None:
            return Delivery.UNREACHABLE
        socket.write(handoff.VERSION_REQUEST)
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        received = _read_until(socket, handoff.ASK_END, self._VERSION_TIMEOUT_S)
        hung_up = socket.state() != QLocalSocket.LocalSocketState.ConnectedState
        socket.disconnectFromServer()
        if received.startswith(handoff.ACK) and received.endswith(handoff.ASK_END):
            return received[len(handoff.ACK):-len(handoff.ASK_END)].decode("ascii", "replace")
        if not received and hung_up:
            return Delivery.IGNORED
        return Delivery.NO_ANSWER

    def is_answering(self) -> bool:
        """Whether a resident is listening, asked without claiming its place."""
        return self._resident() is not None

    def _send_expecting_ack(self, payload: bytes) -> Delivery:
        """Send `payload` and tell a hang-up from silence. A resident from
        before the editors disconnects as soon as it has read, which ends
        the wait at once; one that is merely busy keeps the connection open
        and answers when its event loop comes back.
        """
        socket = self._connect()
        if socket is None:
            return Delivery.UNREACHABLE
        socket.write(payload)
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        # Asked for first: on Windows the wait above can take the answer in as
        # well, and this one would then wait for a second.
        if socket.bytesAvailable() or socket.waitForReadyRead(
            int(handoff.ACK_TIMEOUT_S * 1000)
        ):
            replied = bytes(socket.read(len(handoff.ACK)))
            delivery = Delivery.ACKNOWLEDGED if replied == handoff.ACK else Delivery.IGNORED
        elif socket.state() == QLocalSocket.LocalSocketState.ConnectedState:
            delivery = Delivery.NO_ANSWER
        else:
            delivery = Delivery.IGNORED
        socket.disconnectFromServer()
        return delivery

    def _send(self, payload: bytes) -> None:
        socket = self._connect()
        if socket is None:
            return
        socket.write(payload)
        # Flushed before disconnecting: this process exits the moment
        # `main()` returns, and an unflushed byte dies with it -- the
        # request would be sent, accepted, and silently empty.
        socket.waitForBytesWritten(self._CONNECT_TIMEOUT_MS)
        socket.disconnectFromServer()

    def listen(
        self,
        on_snip_request: Callable[[], None],
        on_settings_request: Callable[[], None],
        on_open_request: Callable[[Path], None],
        on_editor_request: Callable[[str], None],
        on_history_request: Callable[[], None] | None = None,
        on_quit_request: Callable[[], None] | None = None,
        on_record_request: Callable[[], None] | None = None,
        on_tool_request: Callable[[str], None] | None = None,
        on_copy_request: Callable[[Path], None] | None = None,
        on_ask_request: Callable[[str, SnipReply], None] | None = None,
    ) -> None:
        if self._server is None:
            raise RuntimeError("listen() called before a successful try_claim()")
        handlers = _Handlers(
            on_snip_request, on_settings_request, on_open_request,
            on_editor_request, on_history_request, on_quit_request,
            on_record_request, on_tool_request, on_copy_request, on_ask_request,
        )
        server = self._server

        def _accept() -> None:
            while (connection := server.nextPendingConnection()) is not None:
                self._serve(connection, handlers)

        server.newConnection.connect(_accept)

    def _serve(self, connection: QLocalSocket, handlers: _Handlers) -> None:
        """Answer one connection, once it has said something or hung up.

        Driven by readyRead rather than a waitForReadyRead() inside the
        newConnection slot: on Windows' named-pipe backend that nested wait
        could miss bytes the client had already flushed, so a launcher's
        editor request was hung up on unread and it opened a second snipux
        instead.
        """
        answered = False
        # A probe sends nothing; the timeout is what tells it apart from
        # a request and lets its connection go. Parented to the
        # connection, so it is deleted with it.
        timeout = QTimer(connection)
        timeout.setSingleShot(True)

        def answer() -> None:
            nonlocal answered
            if answered:
                return
            answered = True
            self._unanswered.discard(connection)
            # Nothing of this connection may call back into Python once
            # it is answered: a socket being torn down (the server with
            # it, at exit) still emits, onto a half-destroyed object.
            timeout.stop()
            connection.readyRead.disconnect(answer)
            connection.disconnected.disconnect(answer)
            timeout.timeout.disconnect(answer)
            self._act_on(connection, timeout, handlers)

        # Qt owns the connection, so nothing in Python need hold it, and
        # the collector then clears `answer` while it is still connected:
        # the next byte, or the timeout, crashed snipux.
        self._unanswered.add(connection)
        connection.readyRead.connect(answer)
        # A probe hangs up without sending; no need to wait it out.
        connection.disconnected.connect(answer)
        timeout.timeout.connect(answer)
        timeout.start(self._READ_TIMEOUT_MS)
        if connection.bytesAvailable():
            answer()

    def _act_on(
        self, connection: QLocalSocket, timeout: QTimer, handlers: _Handlers
    ) -> None:
        """Acked once recognised and before it is acted on: the launcher is
        waiting, and opening a window takes a moment."""
        received = connection.readAll().data()
        if received[:1] == handoff.ASK_REQUEST_PREFIX and handlers.ask is not None:
            self._keep_for_an_answer(connection, received[1:], handlers.ask)
            return
        if received == handoff.VERSION_REQUEST:
            version = snipux.__version__.encode("ascii", "replace")
            self._reply(connection, timeout, handoff.ACK + version + handoff.ASK_END)
            return
        handle = self._recognise(received, handlers)
        if handle is not None and received[:1] in handoff.ACKED_REQUESTS:
            self._reply(connection, timeout, handoff.ACK)
        else:
            connection.disconnectFromServer()
            connection.deleteLater()
        if handle is not None:
            handle()

    def _reply(self, connection: QLocalSocket, timeout: QTimer, message: bytes) -> None:
        connection.write(message)
        connection.waitForBytesWritten(self._ACK_WRITE_TIMEOUT_MS)
        # The launcher hangs up, having read it. Hanging up first
        # throws away, on Windows, what it has not read yet, and
        # it opened a second snipux. `deleteLater` is Qt's own
        # and no call back into Python.
        connection.disconnected.connect(connection.deleteLater)
        timeout.timeout.connect(connection.deleteLater)
        timeout.start(self._READ_TIMEOUT_MS)

    def _keep_for_an_answer(
        self, connection: QLocalSocket, asked: bytes,
        ask: Callable[[str, SnipReply], None],
    ) -> None:
        """Acked like the rest, then held open: the answer is the snip the
        user takes, and that is minutes away. The reply lets it go."""
        connection.write(handoff.ACK)
        connection.waitForBytesWritten(self._ACK_WRITE_TIMEOUT_MS)
        ask(asked.decode("utf-8", "replace"), SocketReply(connection))

    def _recognise(
        self, received: bytes, handlers: _Handlers
    ) -> Callable[[], None] | None:
        """What `received` asks for, ready to run, or None for a probe or
        anything malformed -- which is then neither acted on nor acked."""
        if received.startswith(self._REQUEST_BYTE):
            return handlers.snip
        if received.startswith(self._RECORD_REQUEST_BYTE):
            return handlers.record
        if received.startswith(self._SETTINGS_REQUEST_BYTE):
            return handlers.settings
        # `O` is what a launcher from before the editors sends.
        if received[:1] in (self._OPEN_REQUEST_PREFIX, handoff.ROUTED_OPEN_PREFIX) and received[1:]:
            path = Path(os.fsdecode(received[1:]))
            return lambda: handlers.open_path(path)
        copying = received[:1] == handoff.COPY_REQUEST_PREFIX and handlers.copy is not None
        if copying and received[1:]:
            copied = Path(os.fsdecode(received[1:]))
            return lambda: handlers.copy(copied)
        for editor, request in handoff.EDITOR_REQUESTS.items():
            if received == request:
                return lambda: handlers.editor(editor)
        for tool, request in handoff.TOOL_REQUESTS.items():
            if received == request and handlers.tool is not None:
                return lambda: handlers.tool(tool)
        # The whole message, not its first byte: quitting is not something
        # to do for a request that only begins like one.
        if received == handoff.HISTORY_REQUEST:
            return handlers.history
        if received == handoff.QUIT_REQUEST:
            return handlers.quit
        return None
