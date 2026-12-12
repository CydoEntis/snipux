"""The resident's side of `snipux mcp`: a snip the user is asked for, answered
on the line it was asked on, and a file copied for it."""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QRectF, QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from app_support import (  # noqa: F401 - fixtures
    FailingCaptureBackend,
    FakeCaptureBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_capture_frame,
    make_controller,
    make_image,
    make_transport_state,
    qapp,
)
from snipux import handoff, output
from snipux.app import ask_line
from snipux.app.ask_line import understood
from snipux.app.local_socket import QLocalSocketTransport, _Handlers
from snipux.app.recorder.state import ActiveRecording
from snipux.app.transport import SnipReply
from snipux.capture import BackendRegistry
from snipux.overlaychrome import AskedHUD


class Reply(SnipReply):
    def __init__(self):
        self.answers: list[tuple] = []

    def taken(self, path):
        self.answers.append(("taken", path))

    def cancelled(self):
        self.answers.append(("cancelled",))

    def failed(self, reason):
        self.answers.append(("failed", reason))


class TestWhatTheAskerReads:
    @pytest.mark.parametrize("received,hung_up,outcome", [
        (b"KF/x/snip.png\0", True, ask_line.TAKEN),
        (b"KN\0", False, ask_line.CANCELLED),
        (b"KEbusy\0", True, ask_line.FAILED),
        (b"", True, ask_line.OLD),
        (b"", False, ask_line.TIMED_OUT),
        (b"K", False, ask_line.TIMED_OUT),
        (b"KF/x/sn", True, ask_line.FAILED),
    ])
    def test_each_answer(self, received, hung_up, outcome):
        assert understood(received, hung_up=hung_up).outcome == outcome

    def test_the_path_and_the_reason_come_whole(self):
        assert understood(b"KF/x/a b.png\0", hung_up=True).path == Path("/x/a b.png")
        assert understood("KEToo late …\0".encode(), hung_up=True).reason == "Too late …"

    def test_a_copy_names_its_path(self):
        copied = []
        handle = QLocalSocketTransport("snipux-unused")._recognise(b"C/x/a.png", _Handlers(
            lambda: None, lambda: None, lambda path: None, lambda editor: None,
            copy=copied.append,
        ))

        handle()

        assert copied == [Path("/x/a.png")]


class TestTheLine:
    """Both ends over a real socket, in this one process: the asker runs the
    event loop while it waits, so the resident's end is served meanwhile.

    Runs before test_app_recording_responsive.py by its name, and has to: a
    test there calls `QCoreApplication.exit()`, after which no event loop in
    the same process runs."""

    def _resident(self, tmp_path, answer=None):
        name = f"snipux-test-ask-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        asked = []

        def ask(prompt, reply):
            asked.append(prompt)
            if answer is not None:
                QTimer.singleShot(20, lambda: answer(reply))

        server.listen(
            lambda: None, lambda: None, lambda path: None, lambda editor: None,
            on_ask_request=ask if answer is not False else None,
        )
        return name, server, asked

    def test_a_snip_taken_comes_back_as_its_path(self, tmp_path):
        name, server, asked = self._resident(tmp_path, lambda reply: reply.taken(Path("/x/s.png")))

        result = QLocalSocketTransport(name).send_ask_request("Show me é", 5)
        server.release()

        assert asked == ["Show me é"]
        assert (result.outcome, result.path) == (ask_line.TAKEN, Path("/x/s.png"))

    def test_a_cancelled_one_says_so(self, tmp_path):
        name, server, _asked = self._resident(tmp_path, lambda reply: reply.cancelled())

        result = QLocalSocketTransport(name).send_ask_request("", 5)
        server.release()

        assert result.outcome == ask_line.CANCELLED

    def test_one_never_answered_is_given_up_on(self, tmp_path):
        name, server, _asked = self._resident(tmp_path)

        result = QLocalSocketTransport(name).send_ask_request("", 0.3)
        server.release()

        assert (result.outcome, result.acked) == (ask_line.TIMED_OUT, True)

    def test_a_resident_that_does_not_know_the_ask_hangs_up_at_once(self, tmp_path):
        name, server, _asked = self._resident(tmp_path, answer=False)
        began = time.monotonic()

        result = QLocalSocketTransport(name).send_ask_request("", 5)
        server.release()

        assert result.outcome == ask_line.OLD
        assert time.monotonic() - began < 3

    def test_nobody_listening_is_unreachable(self, tmp_path):
        result = QLocalSocketTransport(f"snipux-test-none-{tmp_path.name}").send_ask_request("", 1)

        assert result.outcome == ask_line.UNREACHABLE


def _controller(make_controller, backend=None):
    return make_controller(
        BackendRegistry([backend or FakeCaptureBackend(make_capture_frame())]),
        FakeTransport(make_transport_state()),
        monitor_geometries=[QRectF(0, 0, 400, 200)],
    )


def _landed():
    deadline = time.monotonic() + 10
    while output.saves_in_flight():
        assert time.monotonic() < deadline, "the save never reported back"
        QTest.qWait(1)


class TestTheResidentAsked:
    def test_the_overlay_says_what_was_asked(self, make_controller):
        controller = _controller(make_controller)

        controller.ask_for_snip("Show me the error", Reply())

        hud = controller.overlay.window.notices.hud
        assert isinstance(hud, AskedHUD)
        assert "Show me the error" in [label.text() for label in hud.findChildren(QLabel)]

    def test_a_copied_snip_is_also_saved_for_the_asker(self, make_controller, tmp_path):
        controller = _controller(make_controller)
        reply = Reply()
        controller.ask_for_snip("", reply)
        overlay = controller.overlay.window
        overlay.set_selection(QRect(10, 10, 100, 80))

        overlay.delivery.copy_and_close()

        [(answer, path)] = reply.answers
        assert answer == "taken" and path.parent == tmp_path
        assert not QImage(str(path)).isNull()

    def test_a_snip_saved_after_closing_is_waited_for(self, make_controller, tmp_path):
        controller = _controller(make_controller)
        reply = Reply()
        controller.ask_for_snip("", reply)
        overlay = controller.overlay.window
        overlay.set_selection(QRect(10, 10, 100, 80))

        overlay.delivery.save_and_close()
        _landed()

        [(answer, path)] = reply.answers
        assert answer == "taken" and path.is_file()

    def test_closing_it_is_cancelling(self, make_controller):
        controller = _controller(make_controller)
        reply = Reply()
        controller.ask_for_snip("", reply)

        controller.overlay.window.cancel()

        assert reply.answers == [("cancelled",)]

    def test_a_capture_that_fails_says_why(self, make_controller, monkeypatch):
        controller = _controller(make_controller, FailingCaptureBackend())
        monkeypatch.setattr(controller.notices, "notify", lambda *a, **k: None)
        reply = Reply()

        controller.ask_for_snip("", reply)

        assert reply.answers[0][0] == "failed"

    def test_not_while_the_screen_is_being_recorded(self, make_controller):
        controller = _controller(make_controller)
        controller.recording.state.active = ActiveRecording(object(), "/tmp/r.mp4", "open")
        reply = Reply()
        try:
            controller.ask_for_snip("", reply)
        finally:
            controller.recording.state.active = None

        assert reply.answers[0][0] == "failed"
        assert controller.overlay.window is None

    def test_a_copy_asked_for_lands_on_the_clipboard(self, make_controller, tmp_path):
        controller = _controller(make_controller)
        picture = tmp_path / "shot.png"
        make_image((30, 20)).save(str(picture))

        controller.copy_path(picture)

        assert QGuiApplication.clipboard().image().size().width() == 30
