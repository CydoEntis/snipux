"""The MCP server over streams: lines in, lines out, through the event loop the
way `snipux mcp` runs them -- and once as a real process."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEventLoop

from mcp_support import qapp, tools  # noqa: F401 - qapp is an autouse fixture
from snipux.mcp import serve, streams
from snipux.mcp.toolbox import Tool, ToolBox, text_content

ROOT = Path(__file__).resolve().parent.parent


def _line(message: dict) -> bytes:
    return json.dumps(message).encode() + b"\n"


def _request(request_id, method, **params) -> bytes:
    return _line({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})


def _run_events_until(done, seconds: float) -> None:
    """Deliver events until `done()` or `seconds` are up. Not a QEventLoop:
    once any test before this one has asked the application to quit, a new
    loop's `exec()` returns at once, having delivered nothing."""
    deadline = time.monotonic() + seconds
    while not done() and time.monotonic() < deadline:
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents, 20)


def converse(toolbox, *lines: bytes) -> list[dict]:
    """Send `lines`, end the input, and return every reply once the session
    has finished."""
    out = io.BytesIO()
    session = serve(io.BytesIO(b"".join(lines)), out, toolbox)
    finished = []
    session.finished.connect(lambda: finished.append(True))
    _run_events_until(lambda: finished, 10)  # a hang fails below, not forever
    assert finished, "the session never finished"
    return [json.loads(line) for line in out.getvalue().splitlines()]


def _slow(arguments):
    """A tool that runs the events while it works, as record_screen does."""
    _run_events_until(lambda: False, 0.2)
    return [text_content(f"done {arguments['name']}")]


SLOW = Tool(
    "slow", "Takes a moment.",
    {"type": "object", "properties": {"name": {"type": "string"}}}, _slow,
)


class TestConversation:
    def test_a_client_is_answered_in_order(self):
        replies = converse(
            tools(),
            _request(1, "initialize", protocolVersion="2025-06-18"),
            _line({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            _request(2, "tools/list"),
            _request(3, "ping"),
        )

        assert [reply["id"] for reply in replies] == [1, 2, 3]
        assert replies[0]["result"]["serverInfo"]["name"] == "snipux"
        assert len(replies[1]["result"]["tools"]) == 15

    def test_a_line_that_is_not_json_is_answered_with_a_parse_error(self):
        replies = converse(tools(), b"{oops\n", _request(2, "ping"))

        assert replies[0]["id"] is None
        assert replies[0]["error"]["code"] == -32700
        assert replies[1] == {"jsonrpc": "2.0", "id": 2, "result": {}}

    def test_blank_lines_are_ignored(self):
        replies = converse(tools(), b"\n", b"   \n", _request(1, "ping"))

        assert replies == [{"jsonrpc": "2.0", "id": 1, "result": {}}]

    def test_a_tool_call_waits_for_the_one_before_it_but_a_ping_does_not(self):
        replies = converse(
            ToolBox([SLOW]),
            _request(1, "tools/call", name="slow", arguments={"name": "first"}),
            _request(2, "tools/call", name="slow", arguments={"name": "second"}),
            _request(3, "ping"),
        )

        assert [reply["id"] for reply in replies] == [3, 1, 2]
        assert replies[1]["result"]["content"][0]["text"] == "done first"
        assert replies[2]["result"]["content"][0]["text"] == "done second"

    def test_the_session_ends_with_its_input_and_closes_the_tools(self):
        closed = []
        toolbox = ToolBox([SLOW], closers=[lambda: closed.append(True)])
        out = io.BytesIO()
        session = serve(io.BytesIO(b""), out, toolbox)
        finished = []
        session.finished.connect(lambda: finished.append(True))
        _run_events_until(lambda: finished, 10)

        session.close()

        assert finished
        assert out.getvalue() == b""
        assert closed == [True]

    def test_the_reading_thread_is_done_before_the_process_ends(self, monkeypatch):
        """Left inside its last emit, it took Python down on Windows."""
        pump = streams._pump

        def slow_to_return(source, reader):
            pump(source, reader)
            time.sleep(0.3)

        monkeypatch.setattr(streams, "_pump", slow_to_return)
        session = serve(io.BytesIO(b""), io.BytesIO(), ToolBox([SLOW]))
        finished = []
        session.finished.connect(lambda: finished.append(True))
        _run_events_until(lambda: finished, 10)
        assert session.reading.is_alive()

        session.close()

        assert not session.reading.is_alive()

    def test_a_client_that_is_still_there_does_not_hold_up_the_end(self):
        reads, writes = os.pipe()
        with open(reads, "rb") as source, open(writes, "wb"):
            session = serve(source, io.BytesIO(), ToolBox([SLOW]))
            began = time.monotonic()

            session.close()

            assert time.monotonic() - began < 1
            assert session.reading.is_alive()
        session.reading.join(5)


def _environment(tmp_path) -> dict:
    home = tmp_path / "home"
    home.mkdir()
    return {
        **os.environ,
        "QT_QPA_PLATFORM": "offscreen",
        "HOME": str(home),
        "USERPROFILE": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "PYTHONPATH": str(ROOT),
        # Where it ended, should it not end well.
        "PYTHONFAULTHANDLER": "1",
    }


class TestTheRealProcess:
    def test_snipux_mcp_speaks_the_protocol_on_stdout_and_nothing_else(self, tmp_path):
        sent = b"".join([
            _request(1, "initialize", protocolVersion="2025-06-18"),
            _request(2, "tools/list"),
            _request(3, "tools/call", name="list_screens", arguments={}),
        ])

        result = subprocess.run(
            [sys.executable, "-m", "snipux", "mcp"], input=sent, capture_output=True,
            cwd=ROOT, env=_environment(tmp_path), timeout=60,
        )

        replies = [json.loads(line) for line in result.stdout.splitlines()]
        assert result.returncode == 0, result.stderr
        assert [reply["id"] for reply in replies] == [1, 2, 3]
        assert replies[2]["result"]["isError"] is False
        assert b"snipux mcp" in result.stderr

    def test_what_else_is_printed_goes_to_stderr(self, tmp_path):
        script = textwrap.dedent(f"""
            import subprocess, sys
            from snipux import log
            from snipux.mcp.streams import claim_standard_streams
            source, out = claim_standard_streams()
            print("a stray print")
            log.note("a note")
            subprocess.run([{sys.executable!r}, "-c", "print('a child')"])
            out.write(b'{{"protocol": true}}\\n')
            out.flush()
        """)

        result = subprocess.run(
            [sys.executable, "-c", script], input=b"", capture_output=True,
            cwd=ROOT, env=_environment(tmp_path), timeout=60,
        )

        assert result.returncode == 0, result.stderr
        assert result.stdout == b'{"protocol": true}\n'
        for said in (b"a stray print", b"a note", b"a child"):
            assert said in result.stderr
