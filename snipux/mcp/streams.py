"""The process's stdin and stdout, taken over for the protocol, and the thread
that reads stdin.

Standard output must carry nothing but protocol messages: one stray line and
the client stops understanding the server. Plenty can write there -- `log.note`
prints to stdout by default, and a program snipux starts (tesseract, ffmpeg,
a recorder) inherits descriptor 1. So the protocol gets a private copy of
stdout, and descriptor 1 and `sys.stdout` are pointed at stderr, where a
client shows or logs what a server says about itself.
"""

from __future__ import annotations

import os
import sys
import threading
from typing import BinaryIO, Callable

from PySide6.QtCore import QObject, Signal

from snipux.platform.windows import fill_in_standard_pipes, keep_children_off_stdout
from snipux.worker import start_thread


def claim_standard_streams() -> tuple[BinaryIO, BinaryIO]:
    """What the protocol reads from and writes to. Raises `OSError` when the
    process has no stdin or stdout to speak it over."""
    fill_in_standard_pipes()
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdin is None or sys.stdout is None:
        raise OSError("snipux mcp needs standard input and output to talk to its client")
    sys.stdout.flush()
    stdout_descriptor = sys.stdout.fileno()
    protocol_out = os.fdopen(os.dup(stdout_descriptor), "wb")
    _point_at_stderr(stdout_descriptor)
    keep_children_off_stdout()
    sys.stdout = sys.stderr
    return sys.stdin.buffer, protocol_out


def _point_at_stderr(descriptor: int) -> None:
    try:
        os.dup2(sys.stderr.fileno(), descriptor)
    except (AttributeError, OSError, ValueError):
        # A stderr with no descriptor of its own (`os.devnull` reopened as a
        # Python file has one; a test's capture does not). `sys.stdout` is
        # still pointed away, which covers everything said from Python.
        pass


class LineReader(QObject):
    """Tells the UI thread about each line the client sends, and when it
    stops sending them. Emitted from the reading thread, so a receiver that is
    a QObject on the UI thread gets them queued, in order."""

    line_read = Signal(object)
    ended = Signal()


def read_lines(
    source: BinaryIO, on_line: Callable[[bytes], None], on_end: Callable[[], None]
) -> threading.Thread:
    """Read `source` a line at a time on a thread of its own. `on_line` and
    `on_end` should be methods of a QObject living on the UI thread: that is
    what makes Qt queue the calls there. Wait for the thread it returns before
    the process ends, once `on_end` was called: `ended` arrives while the
    thread is still inside `emit`, and Python taken down there crashes it."""
    reader = LineReader()
    reader.line_read.connect(on_line)
    reader.ended.connect(on_end)
    return start_thread(reader, lambda: _pump(source, reader), "snipux-mcp-stdin")


def _pump(source: BinaryIO, reader: LineReader) -> None:
    try:
        for line in iter(source.readline, b""):
            if line.strip():
                reader.line_read.emit(line)
    except (OSError, ValueError):
        pass  # a closed pipe is the client gone, the same as end of input
    finally:
        reader.ended.emit()
