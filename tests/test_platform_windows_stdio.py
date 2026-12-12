"""Standard streams for `snipux mcp` in a windowed Windows exe, against fake
handles: what a client's pipes become when Python left the streams as None."""

from __future__ import annotations

import io
import os
import sys

import pytest

from snipux.platform.windows import stdio


@pytest.fixture
def windowed(monkeypatch):
    """A windowed process on Windows: the handles a client passed, as the
    descriptors of a real pipe. `go_windowed` then takes the streams away,
    inside the test: pytest puts its own capture back after fixtures run."""
    reading, writing = os.pipe()
    handles = {stdio._STD_INPUT_HANDLE: reading, stdio._STD_OUTPUT_HANDLE: writing}
    monkeypatch.setattr(stdio, "_std_handle", lambda which: handles.get(which))
    monkeypatch.setattr(stdio, "_descriptor_for", lambda handle, flags: handle)
    opened = []

    def go_windowed():
        monkeypatch.setattr(sys, "platform", "win32")
        for name in ("stdin", "stdout", "stderr"):
            monkeypatch.setattr(sys, name, None)
        stdio.fill_in_standard_pipes()
        opened.extend([sys.stdin, sys.stdout, sys.stderr])
        return sys.stdin, sys.stdout, sys.stderr

    yield go_windowed
    for stream in opened:
        if stream is not None:
            stream.close()


def test_the_clients_pipes_become_stdin_and_stdout(windowed):
    stdin, stdout, _stderr = windowed()

    stdout.buffer.write(b"hello\n")
    stdout.flush()

    assert stdin.buffer.readline() == b"hello\n"


def test_stderr_with_no_handle_goes_nowhere_rather_than_failing(windowed):
    _stdin, _stdout, stderr = windowed()

    print("a note", file=stderr)

    assert stderr.name == os.devnull


def test_a_stream_python_already_made_is_left_alone(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    mine = io.StringIO()
    monkeypatch.setattr(sys, "stdout", mine)
    monkeypatch.setattr(sys, "stdin", io.StringIO())
    monkeypatch.setattr(sys, "stderr", io.StringIO())

    stdio.fill_in_standard_pipes()

    assert sys.stdout is mine


def test_nothing_is_touched_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(sys, "stdout", None)

    stdio.fill_in_standard_pipes()

    assert sys.stdout is None


def test_a_child_is_handed_stderr_for_its_output(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(stdio, "_std_handle", lambda which: {stdio._STD_ERROR_HANDLE: 77}[which])
    handed = []
    monkeypatch.setattr(
        stdio, "_set_std_handle", lambda which, handle: handed.append((which, handle))
    )

    stdio.keep_children_off_stdout()

    assert handed == [(stdio._STD_OUTPUT_HANDLE, 77)]


def test_no_handle_is_changed_off_windows(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(stdio, "_set_std_handle", lambda which, handle: pytest.fail("touched"))

    stdio.keep_children_off_stdout()
