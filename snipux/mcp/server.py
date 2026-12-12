"""`snipux mcp`: a process of its own that answers one AI tool over stdio.

Not the resident: no tray, no overlay, no window. It talks to the resident
only for what the resident alone can do -- show a file, copy one, put its
overlay up for a snip the user is asked for (`tools/opening.py`,
`tools/resident.py`). It builds its own `QApplication` -- capture backends and the Windows recorder are
Qt objects, and a recording goes on only while an event loop runs -- and reads
stdin on a thread of its own, so the loop is free while it waits.
"""

from __future__ import annotations

import signal
import sys
from typing import BinaryIO

from PySide6.QtCore import QCoreApplication, QTimer
from PySide6.QtWidgets import QApplication

from snipux import __version__, platform

from .protocol import Server
from .session import Session
from .streams import claim_standard_streams, read_lines
from .toolbox import ToolBox
from .tools import build_toolbox

# How often Python gets a moment to run a signal handler while Qt's loop has
# the thread: a SIGTERM is otherwise noticed only when the next event comes.
_SIGNAL_CHECK_MS = 250


def serve(source: BinaryIO, out: BinaryIO, tools: ToolBox) -> Session:
    """Answer what `source` sends on `out`, from the running event loop.
    `Session.finished` says when the client has gone and every answer is out."""
    session = Session(Server(tools, "snipux", __version__), out)
    read_lines(source, session.receive, session.end_of_input)
    return session


def run() -> int:
    try:
        source, out = claim_standard_streams()
    except OSError as exc:
        print(f"snipux mcp: {exc}", file=sys.stderr)
        return 1
    application = _application()
    session = serve(source, out, build_toolbox())
    session.finished.connect(application.quit)
    _quit_on_terminate(application)
    print(f"snipux mcp {__version__}: ready", file=sys.stderr, flush=True)
    try:
        return application.exec()
    finally:
        # A recording still going is finished, whether the client closed its
        # end or the process was told to stop.
        session.close()


def _application() -> QApplication:
    application = QApplication.instance()
    if application is None:
        platform.current.set_app_identity()
        application = QApplication(sys.argv[:1])
    # It shows no window, and nothing closing is a reason to stop.
    application.setQuitOnLastWindowClosed(False)
    return application


def _quit_on_terminate(application: QCoreApplication) -> None:
    for name in ("SIGTERM", "SIGINT"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_ignored: application.quit())
    ticker = QTimer(application)
    ticker.timeout.connect(lambda: None)
    ticker.start(_SIGNAL_CHECK_MS)
