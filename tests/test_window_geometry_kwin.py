"""Window mode on KDE Plasma's Wayland session: a KWin script asked over a
faked session bus, and what its answer is read as."""

import json
import os
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import jeepney
import pytest
from PySide6.QtCore import QPointF, QRectF
from jeepney import HeaderFields

from snipux import dbus, log
from snipux.app.registries import build_default_geometry_provider
from snipux.capture.geometry import kwin_script
from snipux.capture.geometry.kwin import KWinWindowGeometryProvider


class _KWin:
    """A session bus with KWin's scripting on it, which runs nothing: it
    keeps the script, and the callback answers with `answer`."""

    def __init__(self, answer, error_on=None):
        self.unique_name = ":1.42"
        self.answer = answer
        self.error_on = error_on
        self.calls = []
        self.sent = []
        self.script = None
        self.closed = False
        self._queue = deque()

    @contextmanager
    def filter(self, rule):
        self.rule = rule
        yield self._queue

    def send_and_get_reply(self, message, timeout=None):
        member = message.header.fields[HeaderFields.member]
        self.calls.append((message.header.fields[HeaderFields.path], member, message.body))
        reply = Mock()
        reply.header.message_type = jeepney.MessageType.method_return
        if member == self.error_on:
            reply.header.message_type = jeepney.MessageType.error
            reply.body = ("no such object",)
        elif member == "loadScript":
            self.script = Path(message.body[0]).read_text(encoding="utf-8")
            reply.body = (7,)
        elif member == "run":
            reply.body = ()
            callback = Mock(body=(json.dumps(self.answer),))
            self._queue.append(callback)
        else:
            reply.body = (True,)
        return reply

    def recv_until_filtered(self, queue, timeout=None):
        if not queue:
            raise TimeoutError
        return queue.popleft()

    def send(self, message):
        self.sent.append(message)

    def close(self):
        self.closed = True


@pytest.fixture
def plasma(monkeypatch):
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    monkeypatch.setenv("XDG_CURRENT_DESKTOP", "KDE")


def _bus(monkeypatch, kwin):
    monkeypatch.setattr(dbus, "open_dbus_connection", lambda bus="SESSION", **_kw: kwin)


class TestTheScript:
    def test_it_is_loaded_run_and_unloaded_and_its_answer_returned(self, monkeypatch):
        kwin = _KWin({"windows": []})
        _bus(monkeypatch, kwin)

        answer = kwin_script.run("var x = 1;", "{windows: []}")

        assert answer == {"windows": []}
        assert [member for _path, member, _body in kwin.calls] == [
            "loadScript", "run", "unloadScript",
        ]
        assert kwin.calls[1][0] == "/Scripting/Script7"
        assert kwin.calls[2][2] == (kwin.calls[0][2][1],)
        assert kwin.closed

    def test_it_calls_back_to_this_connection(self, monkeypatch):
        kwin = _KWin({})
        _bus(monkeypatch, kwin)

        kwin_script.run("var x = 1;", "x")

        assert 'callDBus(":1.42", "/org/snipux/KWin", "org.snipux.KWin", "answer"' in kwin.script
        assert "JSON.stringify(x)" in kwin.script

    def test_the_script_file_is_removed_and_the_callback_answered(self, monkeypatch):
        kwin = _KWin({})
        _bus(monkeypatch, kwin)

        kwin_script.run("var x = 1;", "x")

        path = kwin.calls[0][2][0]
        assert not os.path.exists(path)
        assert len(kwin.sent) == 1

    def test_a_kwin_that_will_not_load_it_is_an_error_that_says_so(self, monkeypatch):
        _bus(monkeypatch, _KWin({}, error_on="loadScript"))

        with pytest.raises(kwin_script.KWinScriptError, match="loadScript"):
            kwin_script.run("var x = 1;", "x")

    def test_no_answer_is_an_error_and_the_script_still_unloaded(self, monkeypatch):
        kwin = _KWin({})
        kwin.recv_until_filtered = Mock(side_effect=TimeoutError)
        _bus(monkeypatch, kwin)

        with pytest.raises(kwin_script.KWinScriptError, match="did not answer"):
            kwin_script.run("var x = 1;", "x")

        assert kwin.calls[-1][1] == "unloadScript"


def _provider(answer):
    calls = []

    def run(body, expression):
        calls.append((body, expression))
        if isinstance(answer, Exception):
            raise answer
        return answer

    return KWinWindowGeometryProvider(run=run), calls


_ANSWER = {
    "windows": [
        {"title": "Notes", "x": 100, "y": 50, "width": 400, "height": 300},
        {"title": "Browser", "x": 0, "y": 0, "width": 1920, "height": 1080},
        {"title": "Broken", "x": 0, "y": 0, "width": 0, "height": 10},
    ],
    "active": {"title": "Notes", "x": 100, "y": 50, "width": 400, "height": 300},
}


class TestTheProvider:
    def test_it_answers_only_on_plasmas_wayland_session(self, monkeypatch, plasma):
        assert KWinWindowGeometryProvider().is_available()

        monkeypatch.setenv("XDG_CURRENT_DESKTOP", "GNOME")
        assert not KWinWindowGeometryProvider().is_available()

    def test_window_mode_uses_it_on_plasma(self, plasma):
        assert isinstance(build_default_geometry_provider(), KWinWindowGeometryProvider)

    def test_the_topmost_window_under_the_pointer_is_the_one(self):
        provider, _calls = _provider(_ANSWER)

        assert provider.window_named_at(QPointF(150, 60)) == (
            "Notes", QRectF(100, 50, 400, 300),
        )
        assert provider.window_at(QPointF(1000, 900)) == QRectF(0, 0, 1920, 1080)
        assert len(provider.list_windows()) == 2

    def test_one_question_serves_the_list_and_the_active_window(self):
        provider, calls = _provider(_ANSWER)

        assert provider.active_window() == ("Notes", QRectF(100, 50, 400, 300))
        provider.list_windows()

        assert len(calls) == 1

    def test_its_own_windows_are_left_out_by_the_script(self):
        provider, calls = _provider(_ANSWER)

        provider.list_windows()

        body = calls[0][0]
        assert f"var snipuxPid = {os.getpid()};" in body
        assert 'w.resourceClass !== "snipux"' in body

    def test_a_kwin_that_cannot_be_asked_is_no_windows_and_one_note(self, monkeypatch):
        notes = []
        monkeypatch.setattr(log, "note", lambda text, **_kw: notes.append(text))
        provider, _calls = _provider(kwin_script.KWinScriptError("no KWin"))

        assert provider.list_windows() == []
        assert provider.active_window() is None
        assert len(notes) == 1

    def test_no_active_window_is_none(self):
        provider, _calls = _provider({"windows": [], "active": None})

        assert provider.active_window() is None
