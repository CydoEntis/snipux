import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QCoreApplication, QPoint, QRectF, QTimer
from PySide6.QtWidgets import QSystemTrayIcon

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
    make_capture_frame,
    make_controller,
    make_transport_state,
    qapp,
)
from snipux import setup_desktop
from snipux.app.recorder import takes
from snipux.app.recorder.chrome import _STARTING_LABEL
from snipux.app.recorder.workers import RecorderStopper
from snipux.capture import BackendRegistry
from snipux.flowbars import RecordingBar
from snipux.recording import RecorderRegistry, RecordingPartsError


class TestTheOutlineIsUpBeforeTheRecorderStarts:
    """Reported as "a weird pause flash from when u drag a recording region
    to actually seeing the recording happening".

    Starting a GNOME screencast is a blocking D-Bus round trip -- measured
    at 340-540ms on a real session -- and the outline used to go up *after*
    it returned. So the overlay came down, the UI thread wedged, and for a
    third of a second the screen carried neither the frozen frame nor any
    sign of a recording. Then everything arrived at once.

    The fix is an ordering, which is what these protect: everything the
    user can see goes up first, and only the clock waits for the backend.
    """

    @staticmethod
    def _controller(make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def test_the_chrome_is_shown_before_the_backend_is_started(
        self, make_controller, monkeypatch
    ):
        order = []

        backend = FakeRecordingBackend()
        original_start = backend.start
        def start(rect, path):
            order.append("backend")
            return original_start(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        original_chrome = controller.recording.chrome.show
        def chrome(rect):
            order.append("chrome")
            return original_chrome(rect)
        controller.recording.chrome.show = chrome

        _record(controller, QRectF(50, 50, 200, 150))

        assert order == ["chrome", "backend"]

    def test_the_pill_says_starting_rather_than_claiming_a_clock(
        self, make_controller
    ):
        # GNOME takes ~460ms to build its capture pipeline. A pill reading
        # "0:00" through that claims the recording has begun, so anyone who
        # starts performing on it loses the opening half second.
        seen = {}

        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        original = backend.start
        def start(rect, path):
            hud = controller.recording.bar.widget
            seen["label"] = hud.clock_text() if hud is not None else None
            return original(rect, path)
        backend.start = start

        _record(controller, QRectF(50, 50, 200, 150))

        assert seen["label"] == _STARTING_LABEL
        # And once it really is recording, the clock is a clock again.
        assert controller.recording.bar.widget.clock_text() != _STARTING_LABEL

    def test_the_clock_starts_after_the_backend_not_before(
        self, make_controller
    ):
        # The other half of the same ordering: moving the *visible* work
        # earlier must not drag the elapsed time with it, or every
        # recording would report the backend's start-up as footage.
        seen = {}

        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        original = backend.start
        def start(rect, path):
            seen["clock_at_start"] = controller.recording.live.clock._started_at
            return original(rect, path)
        backend.start = start

        controller.recording.live.clock._started_at = None
        _record(controller, QRectF(50, 50, 200, 150))

        assert seen["clock_at_start"] is None
        assert controller.recording.live.clock._started_at is not None

    def test_a_failed_start_leaves_no_outline_behind(
        self, make_controller
    ):
        # The chrome is up before we know the recording will happen, so the
        # failure path has to take it down again -- otherwise a backend
        # that refuses leaves a red rectangle on screen around nothing.
        # A plain exception, which is what a backend actually raises -- the
        # registry catches `Exception` and wraps the lot.
        backend = FakeRecordingBackend(start_error=RuntimeError("no recorder here"))
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert controller.recording.chrome.region_frame.is_exposed() is False


class TestRegionFrameExposure:
    def test_an_empty_frame_is_not_exposed(self):
        # Nothing shown is not everything shown -- an `all()` over an empty
        # list is True, which would have reported a frame that had never
        # been shown as being on screen.
        from snipux.flowbars import RegionFrame

        assert RegionFrame().is_exposed() is False

    def test_a_prepared_frame_is_transparent_until_revealed(self):
        from snipux.flowbars import RegionFrame

        frame = RegionFrame()
        frame.prepare_around(QRectF(10, 20, 100, 80))

        assert all(edge._colour.alpha() == 0 for edge in frame.widgets())

        frame.reveal()

        assert all(edge._colour.alpha() > 0 for edge in frame.widgets())

    def test_the_single_window_paints_only_outside_the_recorded_area(self):
        from snipux.flowbars import RegionFrame

        frame = RegionFrame(thickness=3)
        frame.prepare_around(QRectF(10, 20, 100, 80), single_window=True)
        frame.reveal()
        image = frame.widgets()[0].grab().toImage()

        assert image.pixelColor(1, 1).alpha() > 0
        assert image.pixelColor(
            image.width() // 2, image.height() // 2
        ).alpha() == 0
        assert frame.widgets()[0].mask().contains(QPoint(1, 1))
        assert not frame.widgets()[0].mask().contains(
            QPoint(image.width() // 2, image.height() // 2)
        )


class TestTheInterfaceStaysAliveWhileTheRecorderStarts:
    """`ScreencastArea` takes ~500ms to answer -- measured, and reproduced
    with `gdbus`, so it is GNOME building its capture pipeline rather than
    anything snipux does. Called on the UI thread it froze the window for
    that whole time, reported as the app feeling stuck between pressing
    Record and recording.

    It does not start any sooner now. Nothing can. These cover the part
    that was fixable: the interface not dying while it happens, and the
    controls that became reachable as a result behaving.
    """

    @staticmethod
    def _slow_backend(delay=0.25):
        backend = FakeRecordingBackend()
        # Opted in, as GnomeScreencastBackend is: these tests are about the
        # off-thread path, and a backend that has not said it is safe there
        # correctly does not take it.
        backend.starts_off_thread = True
        original = backend.start
        def start(rect, path):
            time.sleep(delay)
            return original(rect, path)
        backend.start = start
        return backend

    def _controller(self, make_controller, backend):
        return make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
        )

    def test_the_event_loop_keeps_running_during_the_start(self, make_controller):
        # The whole point. A frozen loop fires no timers at all.
        controller = self._controller(make_controller, self._slow_backend())
        ticks = []
        heartbeat = QTimer()
        heartbeat.setInterval(10)
        heartbeat.timeout.connect(lambda: ticks.append(1))
        heartbeat.start()

        _record(controller, QRectF(50, 50, 200, 150))
        heartbeat.stop()

        assert ticks, "the UI thread was blocked for the whole start"

    def test_the_recording_is_running_by_the_time_the_call_returns(
        self, make_controller
    ):
        # The nested loop exists so callers -- and every existing test --
        # keep seeing a synchronous start.
        controller = self._controller(make_controller, self._slow_backend())

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is not None
        assert controller.recording.state.starting is False

    def test_stop_during_start_up_is_recorded_rather_than_ignored(
        self, make_controller
    ):
        # Deterministic half: with a start in flight there is nothing to
        # stop yet, so the press must be remembered instead of hitting the
        # "no active recording" guard and vanishing.
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)
        controller.recording.state.starting = True

        controller.recording.stop()

        assert controller.recording.state.pending_request == "stop"
        assert not backend.stop_calls

    def test_discard_during_start_up_is_recorded_as_a_discard(
        self, make_controller
    ):
        # The two mean different things once the file exists, so the
        # request has to remember which was asked for.
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.state.starting = True

        controller.recording.discard()

        assert controller.recording.state.pending_request == "discard"

    def test_the_shortcut_during_start_up_means_stop_not_a_new_snip(
        self, make_controller
    ):
        # `start_capture` means "stop" while a recording runs; a recording
        # a few hundred milliseconds from running is the same answer, not
        # an invitation to overlay it.
        controller = self._controller(make_controller, FakeRecordingBackend())
        controller.recording.state.starting = True

        controller.start_capture()

        assert controller.overlay.window is None
        assert controller.recording.state.pending_request == "stop"

    def test_a_stop_asked_for_mid_start_really_stops_the_recording(
        self, make_controller
    ):
        # End to end through the nested loop: pressed 150ms into a 400ms
        # start, comfortably clear of the repaint pump that runs before it.
        backend = self._slow_backend(delay=0.4)
        controller = self._controller(make_controller, backend)
        QTimer.singleShot(150, controller.recording.stop)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert backend.stop_calls, "the backend was never stopped"
        assert controller.recording.state.pending_request is None

    def test_a_backend_that_has_not_opted_in_starts_on_the_ui_thread(
        self, make_controller
    ):
        # The Windows recorder builds a QScreenCapture, a
        # QMediaCaptureSession and a QMediaRecorder in start(). Created on
        # a worker thread they refuse everything stop() later asks of them,
        # and it has no measured need for this anyway -- the delay being
        # fixed is GNOME's D-Bus round trip.
        threads = []

        backend = FakeRecordingBackend()
        assert backend.starts_off_thread is False, "the default must be off"
        original = backend.start
        def start(rect, path):
            threads.append(threading.current_thread())
            return original(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        _record(controller, QRectF(50, 50, 200, 150))

        assert threads == [threading.main_thread()]

    def test_an_opted_in_backend_really_does_start_off_the_ui_thread(
        self, make_controller
    ):
        threads = []

        backend = FakeRecordingBackend()
        backend.starts_off_thread = True
        original = backend.start
        def start(rect, path):
            threads.append(threading.current_thread())
            return original(rect, path)
        backend.start = start

        controller = self._controller(make_controller, backend)
        _record(controller, QRectF(50, 50, 200, 150))

        assert threads and threads[0] is not threading.main_thread()

    def test_the_recorder_is_handed_the_frame_rate_and_cursor_from_settings(
        self, make_controller, monkeypatch
    ):
        # Read by the controller at each start, so a change in Settings
        # takes effect on the next recording, and handed to the recorder
        # rather than left for it to look up.
        monkeypatch.setattr(setup_desktop, "load_recording_frame_rate", lambda: 15)
        monkeypatch.setattr(setup_desktop, "load_recording_draw_cursor", lambda: False)
        backend = FakeRecordingBackend()
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert backend.options.frame_rate == 15
        assert backend.options.draw_cursor is False

    def test_a_failed_start_still_raises_through_the_nested_loop(
        self, make_controller
    ):
        # The worker catches the exception and hands it back; it must be
        # re-raised on the UI thread rather than swallowed into a silent
        # non-recording.
        backend = FakeRecordingBackend(start_error=RuntimeError("no recorder"))
        controller = self._controller(make_controller, backend)

        _record(controller, QRectF(50, 50, 200, 150))

        assert controller.recording.state.active is None
        assert controller.recording.state.starting is False


class _HeldStopBackend(FakeRecordingBackend):
    """A recorder whose `stop()` does not return until the test lets it,
    which is what makes "while the stop is in flight" a moment a test can
    stand in rather than a sleep it hopes to land inside.
    """

    stops_off_thread = True

    # Only reached when the code under test is wrong (the stop ran on the
    # UI thread, so nothing could release it). Bounded so that fails
    # rather than hangs.
    _GIVE_UP_AFTER_S = 5

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.entered = threading.Event()
        self.release = threading.Event()
        self.stop_threads = []
        self.finished = False

    def stop(self):
        self.stop_threads.append(threading.current_thread())
        self.entered.set()
        if not self.release.wait(self._GIVE_UP_AFTER_S):
            raise RuntimeError("the test never released the stop")
        try:
            super().stop()
        finally:
            self.finished = True


class TestTheInterfaceStaysAliveWhileTheRecorderStops:
    """GNOME's `stop()` joins a paused recording's pieces and muxes its
    sound with ffmpeg before it returns, and gpu-screen-recorder's waits
    for the recorder to close its file. Called on the UI thread, the bar
    read "Saving…" over an app that answered nothing until it was done.

    The stop is no quicker now. These cover the interface staying alive
    while it runs, and everything that became reachable as a result --
    a second Stop, the shortcut, Discard, Pause, Quit -- leaving the file
    being saved alone.
    """

    @pytest.fixture(autouse=True)
    def _a_tray(self, monkeypatch):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )

    @pytest.fixture(autouse=True)
    def _a_recording_temp_folder_of_its_own(self, monkeypatch, tmp_path):
        # These tests look at the temp file while a stop is in flight. The
        # real folder is shared with every other snipux on the machine,
        # and each one empties it when it starts -- another test run
        # included.
        folder = tmp_path / "recording-temp"
        folder.mkdir()
        monkeypatch.setattr(takes, "recording_temp_dir", lambda: folder)

    def _recording(self, make_controller, monkeypatch, backend, after="save"):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay", after)
        said = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: said.append(text))
        return controller, said

    @staticmethod
    def _stop_and_meanwhile(controller, backend, act):
        """Press Stop, run `act` on the UI thread once the backend's stop
        is genuinely in flight on its worker, then let the stop finish."""
        def meanwhile():
            assert backend.entered.wait(backend._GIVE_UP_AFTER_S)
            try:
                act()
            finally:
                backend.release.set()

        QTimer.singleShot(0, meanwhile)
        controller.recording.stop()

    def test_an_opted_in_backend_stops_off_the_ui_thread(
        self, make_controller, monkeypatch
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        assert backend.stop_threads
        assert backend.stop_threads[0] is not threading.main_thread()

    def test_a_backend_that_has_not_opted_in_stops_on_the_ui_thread(
        self, make_controller, monkeypatch
    ):
        # The Windows recorder is QObjects that belong to the UI thread,
        # and its stop was measured at 22-49ms: nothing to fix, and a
        # worker thread would break it.
        threads = []
        backend = FakeRecordingBackend()
        assert backend.stops_off_thread is False, "the default must be off"
        original = backend.stop
        def stop():
            threads.append(threading.current_thread())
            return original()
        backend.stop = stop
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        controller.recording.stop()

        assert threads == [threading.main_thread()]

    def test_the_event_loop_keeps_running_during_the_stop(
        self, make_controller, monkeypatch
    ):
        # A frozen loop fires no timers, so a stop only a timer can release
        # never would be.
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        ticks = []
        heartbeat = QTimer()
        heartbeat.setInterval(10)
        def tick():
            ticks.append(1)
            backend.release.set()
        heartbeat.timeout.connect(tick)
        heartbeat.start()

        controller.recording.stop()
        heartbeat.stop()

        assert ticks, "the UI thread was blocked for the whole stop"
        assert backend.stop_calls == [True]

    def test_the_bar_reads_saving_and_the_file_stays_put_until_the_stop_returns(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        _rect, temp_path = backend.start_calls[0]
        seen = {}
        def look():
            seen["temp file still there"] = Path(temp_path).exists()
            seen["landed"] = list(tmp_path.glob("*.mp4"))
            seen["still the active recording"] = controller.recording.state.active is not None
            seen["bar"] = controller.recording.bar.widget.state()

        self._stop_and_meanwhile(controller, backend, look)

        assert seen == {
            "temp file still there": True,
            "landed": [],
            "still the active recording": True,
            "bar": RecordingBar.SAVING,
        }
        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert not Path(temp_path).exists()
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_a_second_stop_during_the_stop_does_not_stop_it_twice(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend()
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.stop)

        assert backend.stop_calls == [True]
        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert len([line for line in said if "saved to" in line]) == 1

    def test_the_shortcut_during_the_stop_neither_stops_again_nor_opens_a_snip(
        self, make_controller, monkeypatch
    ):
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.start_capture)

        assert controller.overlay.window is None
        assert backend.stop_calls == [True]

    def test_discard_during_the_stop_leaves_the_recording_to_be_saved(
        self, make_controller, monkeypatch, tmp_path
    ):
        # The user pressed Stop first, and the recording is already being
        # written out. The bar that follows offers Discard for the file.
        backend = _HeldStopBackend()
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.on_discard_clicked)

        assert len(list(tmp_path.glob("*.mp4"))) == 1
        assert "Recording discarded." not in said
        assert backend.stop_calls == [True]

    def test_pause_during_the_stop_does_not_reach_the_backend(
        self, make_controller, monkeypatch
    ):
        # The worker thread owns the backend until it reports back.
        backend = _HeldStopBackend(can_pause=True)
        controller, _said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, controller.recording.live.toggle_pause)

        assert backend.pause_calls == []

    def test_a_stop_that_fails_off_the_ui_thread_is_reported_and_lands_nothing(
        self, make_controller, monkeypatch, tmp_path
    ):
        backend = _HeldStopBackend(
            stop_error=RuntimeError("did not stop cleanly; the video may be incomplete")
        )
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        assert said == [
            "Stopping the recording failed: "
            "did not stop cleanly; the video may be incomplete"
        ]
        assert list(tmp_path.glob("*.mp4")) == []
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_pieces_that_could_not_be_joined_off_thread_are_still_kept(
        self, make_controller, monkeypatch, tmp_path
    ):
        piece = tmp_path / "staging" / "take.webm"
        piece.parent.mkdir()
        piece.write_bytes(b"a piece")
        backend = _HeldStopBackend(
            stop_error=RecordingPartsError("could not join", [str(piece)])
        )
        controller, said = self._recording(make_controller, monkeypatch, backend)

        self._stop_and_meanwhile(controller, backend, lambda: None)

        (kept,) = tmp_path.glob("*.webm")
        assert len(said) == 1 and str(kept) in said[0]

    def test_quitting_during_the_stop_waits_for_the_file_before_landing_it(
        self, make_controller, monkeypatch, tmp_path
    ):
        # `QApplication.quit()` comes down to `exit()`, which ends every
        # running event loop -- the one waiting on the worker included. So
        # that loop returning is not the stop returning.
        backend = _HeldStopBackend()
        controller, _said = self._recording(make_controller, monkeypatch, backend)
        finished_when_waited_on = []
        wait = RecorderStopper.wait_until_finished
        def release_then_wait(stopper):
            finished_when_waited_on.append(backend.finished)
            backend.release.set()
            wait(stopper)
        monkeypatch.setattr(
            RecorderStopper, "wait_until_finished", release_then_wait
        )
        def quit_mid_stop():
            assert backend.entered.wait(backend._GIVE_UP_AFTER_S)
            QCoreApplication.exit(0)

        QTimer.singleShot(0, quit_mid_stop)
        controller.recording.stop()

        assert finished_when_waited_on == [False]
        assert backend.finished
        assert len(list(tmp_path.glob("*.mp4"))) == 1
