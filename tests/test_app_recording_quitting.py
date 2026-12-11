"""Quitting with a recording under way.

Runs before test_app_recording_responsive.py by its name, and has to: a test
there calls `QCoreApplication.exit()`, after which no event loop in the same
process runs, and the ones here wait in one.
"""

import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEventLoop, QRectF, QTimer
from PySide6.QtWidgets import QApplication, QSystemTrayIcon

from app_support import (
    FakeCaptureBackend,
    FakeRecordingBackend,
    FakeTransport,
    _assume_integration_points_here,
    _assume_setup_already_ran,
    _assume_updates_checked_today,
    _record,
    _recording_folders_of_their_own,
    _recordings_land_in_a_temp_folder,
    _windows_land_where_they_are_put,
    close_editor,
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import output, platform
from snipux.app.recorder import workers
from snipux.capture import BackendRegistry
from snipux.recording import RecorderRegistry


class TestQuittingWhileRecording:
    """Quit, an update and the session ending all used to leave the only
    copy of the recording for the next launch to delete."""

    @pytest.fixture(autouse=True)
    def _no_real_quit(self, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        self.quits = []
        monkeypatch.setattr(
            QApplication, "quit", lambda *_: self.quits.append(True), raising=False
        )

    def _recording(self, make_controller, monkeypatch, after="save", backend=None):
        backend = backend or FakeRecordingBackend()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", after)
        _backend, path, _after = controller.recording.state.active
        Path(path).write_bytes(b"the take")
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        return controller, backend, said

    @pytest.mark.parametrize("after", ["save", "instant", "open", "gif"])
    def test_the_recording_is_stopped_and_saved_first(
        self, make_controller, monkeypatch, tmp_path, after
    ):
        # Whatever it was for: a clipboard, a player and a conversion all
        # end with the process.
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        controller, backend, said = self._recording(make_controller, monkeypatch, after)

        controller.quit()

        assert backend.stop_calls == [True]
        (kept,) = tmp_path.glob("*.mp4")
        assert kept.read_bytes() == b"the take"
        assert copied == [] and controller.editors.players == []
        assert self.quits == [True]

    def test_the_session_ending_saves_it_too_and_only_once(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend, _said = self._recording(make_controller, monkeypatch)

        controller.finish_recording_work()
        controller.finish_recording_work()

        assert backend.stop_calls == [True]
        assert len(list(tmp_path.glob("*.mp4"))) == 1

    def test_the_next_recording_goes_where_it_is_asked_to(
        self, make_controller, monkeypatch, tmp_path
    ):
        # Quit can be refused, by a window with work to lose.
        controller, _backend, _said = self._recording(make_controller, monkeypatch)
        controller.quit()
        copied = []
        monkeypatch.setattr(output, "copy_file_to_clipboard", copied.append)
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "instant")

        controller.recording.stop()

        assert len(copied) == 1

    def test_a_recorder_still_starting_is_stopped_and_saved(
        self, make_controller, monkeypatch, tmp_path
    ):
        class _SlowStart(FakeRecordingBackend):
            starts_off_thread = True

            def __init__(self):
                super().__init__()
                self.entered = threading.Event()
                self.release = threading.Event()

            def start(self, rect, path):
                self.entered.set()
                self.release.wait(20)
                Path(path).write_bytes(b"the take")
                return super().start(rect, path)

        backend = _SlowStart()
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        def quit_meanwhile():
            if not backend.entered.is_set():
                return
            poll.stop()
            controller.quit()
            # What the real quit() does to the loop waiting on the worker.
            # Not `exit()`: it also ends every loop any later test starts.
            loops[-1].quit()
            backend.release.set()

        loops = []

        class _Loop(QEventLoop):
            def __init__(self):
                super().__init__()
                loops.append(self)

        # A class, so the flags read off it are still there.
        monkeypatch.setattr(workers, "QEventLoop", _Loop)

        poll = QTimer()
        poll.setInterval(5)
        poll.timeout.connect(quit_meanwhile)
        poll.start()
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")

        assert backend.stop_calls == [True], "left a recorder running"
        assert [path.read_bytes() for path in tmp_path.glob("*.mp4")] == [b"the take"]

    @pytest.mark.skipif(sys.platform == "win32", reason="POSIX signals")
    def test_being_told_to_go_saves_it(self, make_controller, monkeypatch, tmp_path):
        controller, backend, _said = self._recording(make_controller, monkeypatch)

        os.kill(os.getpid(), signal.SIGTERM)
        deadline = time.monotonic() + 10
        while not self.quits and time.monotonic() < deadline:
            QApplication.processEvents()

        assert backend.stop_calls == [True] and self.quits
        assert signal.getsignal(signal.SIGTERM) is signal.SIG_DFL

    def test_an_update_installs_itself_once_it_is_over(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend, said = self._recording(make_controller, monkeypatch)
        installed = []
        monkeypatch.setattr(
            platform.current, "install_update", installed.append, raising=False
        )
        update = tmp_path / "Snipux.AppImage"

        controller.update_installer.on_downloaded(update)
        controller.update_installer._install_waiting()
        controller.update_installer.install_available()

        assert installed == [] and controller.update_installer._timer.isActive()
        assert len(said) == 2 and all("recording is running" in line for line in said)

        controller.recording.stop()
        controller.recording.finished.close()
        controller.update_installer._install_waiting()

        assert installed == [update] and not controller.update_installer._timer.isActive()

    def test_a_waiting_update_lets_the_editor_be(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend, _said = self._recording(make_controller, monkeypatch)
        installed = []
        monkeypatch.setattr(
            platform.current, "install_update", installed.append, raising=False
        )
        controller.update_installer.on_downloaded(tmp_path / "Snipux.AppImage")
        controller.recording.stop()
        controller.recording.finished.close()
        controller.open_editor()

        controller.update_installer._install_waiting()
        assert installed == []

        controller.update_installer.install_available()
        assert len(installed) == 1, "asked for again, it does not wait"
        close_editor(controller)
