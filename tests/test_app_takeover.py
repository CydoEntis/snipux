"""A plain launch that finds an older snipux running takes its place, and one
that finds the same version or a newer one asks it for Settings, as before.

Seen on a real Windows PC: a pip-installed 1.6.1 left in the tray after its
files were deleted was handed the new install's launch, and nothing opened.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import snipux
from app_support import (  # noqa: F401 - fixtures
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    make_transport_state,
    qapp,
)
from snipux.app import resident, takeover
from snipux.app.controller import AppController
from snipux.app.local_socket import QLocalSocketTransport
from snipux.app.takeover import hand_over_or_take_over
from snipux.app.transport import Delivery
from snipux.capture import BackendRegistry

OLDER = "0.1.0"
NEWER = "99.0.0"


class Clock:
    """Time that passes only when slept through."""

    def __init__(self):
        self.now = 0.0
        self.slept = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds
        self.slept += seconds


def _running(version, *, quits=True):
    """A transport that finds a resident of `version` running -- a Delivery
    for one that does not say -- which quits when asked, or does not."""
    state = make_transport_state()
    state["claimed"] = True
    state["resident_version"] = version
    state["quits_asked"] = 0

    def quit_asked():
        state["quits_asked"] += 1
        if quits:
            state["claimed"] = False

    state["primary_on_quit_request"] = quit_asked
    return state, FakeTransport(state)


def _decide(transport):
    told, clock = [], Clock()
    finished = hand_over_or_take_over(
        transport, tell=told.append, sleep=clock.sleep, clock=clock
    )
    return finished, told, clock


class TestWhatALaunchDoesAboutTheOneRunning:
    @pytest.mark.parametrize("version", [snipux.__version__, NEWER])
    def test_the_same_or_a_newer_one_is_asked_for_settings(self, version):
        state, transport = _running(version)

        finished, told, _ = _decide(transport)

        assert finished == 0 and told == []
        assert state["forwarded_settings_requests"] == 1
        assert state["quits_asked"] == 0

    def test_an_older_one_is_asked_to_quit_and_its_place_taken(self):
        state, transport = _running(OLDER)

        finished, told, _ = _decide(transport)

        assert finished is None and told == []
        assert state["quits_asked"] == 1
        assert state["claimed"] is True
        assert state["forwarded_settings_requests"] == 0

    def test_one_too_old_to_say_counts_as_older(self):
        # Every snipux before the question hangs up on it.
        state, transport = _running(Delivery.IGNORED)

        finished, _, _ = _decide(transport)

        assert finished is None
        assert state["quits_asked"] == 1

    def test_one_too_busy_to_say_is_asked_for_settings_as_before(self):
        state, transport = _running(Delivery.NO_ANSWER)

        finished, _, _ = _decide(transport)

        assert finished == 0
        assert state["forwarded_settings_requests"] == 1
        assert state["quits_asked"] == 0

    def test_an_older_one_that_does_not_quit_is_reported_not_handed_over(self):
        state, transport = _running(OLDER, quits=False)

        finished, told, clock = _decide(transport)

        assert finished == 1
        assert len(told) == 1 and "older Snipux" in told[0]
        assert state["forwarded_settings_requests"] == 0
        # Waited for, but not for ever.
        assert takeover._QUIT_WAIT_S <= clock.slept < takeover._QUIT_WAIT_S + 1

    def test_one_too_old_to_know_quit_is_reported_at_once(self):
        state, transport = _running(Delivery.IGNORED, quits=False)
        state["acknowledges"] = Delivery.IGNORED

        finished, told, clock = _decide(transport)

        assert finished == 1 and len(told) == 1
        assert clock.slept == 0

    def test_a_launch_that_won_the_place_meanwhile_is_handed_over_to(self):
        state, transport = _running(OLDER, quits=False)

        def another_launch_took_it():
            state["quits_asked"] += 1
            state["resident_version"] = snipux.__version__

        state["primary_on_quit_request"] = another_launch_took_it

        finished, told, _ = _decide(transport)

        assert finished == 0 and told == []
        assert state["forwarded_settings_requests"] == 1


class TestRunResidentApp:
    @pytest.fixture
    def built(self, monkeypatch):
        monkeypatch.setattr(QApplication, "exec", lambda self: 0)
        created = []

        class Tracking(AppController):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                created.append(self)

        monkeypatch.setattr(resident, "AppController", Tracking)
        yield created
        for controller in created:
            controller.tray.qt.hide()

    def test_takes_an_older_ones_place_and_becomes_the_resident(self, built):
        state, transport = _running(OLDER)

        result = resident.run_resident_app(registry=BackendRegistry(), transport=transport)

        assert result == 0
        assert state["quits_asked"] == 1
        assert len(built) == 1
        # Listening for what later launches ask: it is the resident now.
        assert state["primary_on_request"] is not None

    def test_says_so_when_an_older_one_will_not_quit(self, built, monkeypatch):
        state, transport = _running(OLDER, quits=False)
        told = []
        monkeypatch.setattr(takeover, "_tell", told.append)
        monkeypatch.setattr(takeover, "_QUIT_WAIT_S", 0.05)

        result = resident.run_resident_app(registry=BackendRegistry(), transport=transport)

        assert result == 1
        assert len(told) == 1
        assert built == []
        assert state["forwarded_settings_requests"] == 0


class TestTheVersionOverARealSocket:
    def test_the_resident_answers_with_its_version(self, tmp_path):
        # From a second process, so this one's event loop can serve the
        # resident's side while the asker waits.
        name = f"snipux-test-version-{tmp_path.name}"
        server = QLocalSocketTransport(name)
        assert server.try_claim()
        server.listen(lambda: None, lambda: None, lambda path: None, lambda editor: None)
        root = Path(__file__).resolve().parent.parent
        code = (
            f"import sys; sys.path.insert(0, {str(root)!r}); "
            "from PySide6.QtCore import QCoreApplication; qt = QCoreApplication([]); "
            "from snipux.app.local_socket import QLocalSocketTransport; "
            f"print(QLocalSocketTransport({name!r}).ask_version())"
        )
        client = subprocess.Popen(
            [sys.executable, "-c", code], cwd=root, stdout=subprocess.PIPE, text=True
        )
        try:
            deadline = time.monotonic() + 30
            while client.poll() is None and time.monotonic() < deadline:
                QApplication.processEvents()
                QTest.qWait(10)
        finally:
            server.release()

        assert client.stdout.read().strip() == snipux.__version__

    def test_one_from_before_the_question_hangs_up_on_it(self, tmp_path):
        name = f"snipux-standin-old-{tmp_path.name}"
        script = Path(__file__).resolve().parent / "standin_resident.py"
        process = subprocess.Popen(
            [sys.executable, str(script), name, "old"], stdout=subprocess.PIPE, text=True
        )
        try:
            assert process.stdout.readline().strip() == "ready"
            started = time.monotonic()
            answer = QLocalSocketTransport(name).ask_version()
            waited = time.monotonic() - started
        finally:
            process.terminate()
            process.communicate(timeout=10)

        assert answer is Delivery.IGNORED
        # A hang-up is not a timeout.
        assert waited < QLocalSocketTransport._VERSION_TIMEOUT_S / 2

    def test_nobody_running_is_unreachable(self, tmp_path):
        assert QLocalSocketTransport(f"snipux-nobody-{tmp_path.name}").ask_version() is (
            Delivery.UNREACHABLE
        )
