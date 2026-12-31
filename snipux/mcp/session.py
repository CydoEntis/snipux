"""One client's conversation with the server, on the UI thread."""

from __future__ import annotations

import sys
import threading
from collections import deque
from typing import BinaryIO

from PySide6.QtCore import QObject, Signal

from .protocol import ProtocolError, Server, decode, encode, error_reply, is_tool_call

# For the reading thread to return once it has said the input is over. It has
# nothing left to do by then, so this is only not to hang should it.
_LAST_WORD_S = 5


class Session(QObject):
    """Answers each line the client sends, and says when it is over.

    One tool call at a time. A tool can run the event loop while it works --
    `record_screen` waits on it for as long as it records, and a capture
    backend may wait on a portal -- and a line that arrives meanwhile is
    delivered inside that wait. A second tool call then would start while
    the first is half done, so it is held until the first has answered.
    Everything else (`ping`, `tools/list`) is answered at once: a client
    checking the server is alive should not have to wait for a recording.
    """

    finished = Signal()

    def __init__(self, server: Server, out: BinaryIO):
        super().__init__()
        # The thread the lines come from, where there is one.
        self.reading: threading.Thread | None = None
        self._server = server
        self._out = out
        self._held: deque[dict] = deque()
        self._calling = False
        self._input_ended = False
        self._is_finished = False

    def receive(self, line: bytes) -> None:
        try:
            message = decode(line)
        except ProtocolError as exc:
            self._send(error_reply(exc.request_id, exc.code, str(exc)))
            return
        if is_tool_call(message) and self._calling:
            self._held.append(message)
            return
        self._answer(message)
        self._answer_held()

    def end_of_input(self) -> None:
        """The client has closed its side. What it already sent is still
        answered, then the session finishes."""
        self._input_ended = True
        self._finish_if_done()

    def close(self) -> None:
        self._server.close()
        # Still blocked on the client, it is safe to leave behind.
        if self.reading is not None and self._input_ended:
            self.reading.join(_LAST_WORD_S)

    def _answer(self, message: dict) -> None:
        calling = is_tool_call(message)
        self._calling = self._calling or calling
        try:
            reply = self._server.answer(message)
        finally:
            if calling:
                self._calling = False
        if reply is not None:
            self._send(reply)

    def _answer_held(self) -> None:
        while self._held and not self._calling:
            self._answer(self._held.popleft())
        self._finish_if_done()

    def _finish_if_done(self) -> None:
        if self._input_ended and not self._calling and not self._held and not self._is_finished:
            self._is_finished = True
            self.finished.emit()

    def _send(self, message: dict) -> None:
        try:
            self._out.write(encode(message))
            self._out.flush()
        except (OSError, ValueError) as exc:
            # The client is gone; its end of input is on its way too.
            print(f"snipux mcp: could not answer: {exc}", file=sys.stderr)
