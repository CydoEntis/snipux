import time
from pathlib import Path

from PySide6.QtCore import QRectF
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
from snipux import platform
from snipux.app.controller import AppController
from snipux.capture import BackendRegistry
from snipux.design import tokens
from snipux.flowbars import RecordingBar
from snipux.recording import RecorderRegistry, RecordingPartsError


class TestAppControllerRecording:
    """SNX-122: `_on_recording_requested` is app's half of "committing a
    selection on the recording side ... starts the recorder on that rect"
    -- `OverlayWindow._commit_selection`'s record branch is what calls it,
    covered from the overlay side in test_overlay.py's own
    `TestCommitToRecord`.
    """

    def test_committing_arms_and_the_start_press_begins_an_off_delay_recording(
        self, make_controller
    ):
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        rect = QRectF(10, 20, 300, 200)

        controller.recording.request(rect, "No delay")

        # Committing a selection only arms: nothing is recording yet, and
        # the pill is offering to start. This gap is the whole point --
        # there used to be no moment between choosing and recording, so
        # every recording opened with the user getting ready.
        assert backend.start_calls == []
        assert controller.recording.state.armed is not None
        assert controller.recording.bar.widget.state() == RecordingBar.READY

        controller.recording.begin()

        assert len(backend.start_calls) == 1
        started_rect, path = backend.start_calls[0]
        assert started_rect == rect
        # ticket 8's own seam: the backend that actually started, held
        # alongside the path it's writing to, for a later `.stop()`.
        # ticket 9 adds the third element: `after`, defaulted here since
        # this call only passed (rect, delay) -- see `_on_recording_requested`.
        assert controller.recording.state.active == (
            backend,
            path,
            tokens.RECORD_AFTER_DEFAULT,
        )

    def test_a_non_off_delay_counts_down_on_the_pill_before_starting(
        self, make_controller
    ):
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        controller.recording.request(QRectF(0, 0, 100, 100), "3s")

        # Armed, but not counting: the countdown belongs to Start, not to
        # committing the selection.
        assert backend.start_calls == []
        assert controller.recording.countdown._timer is None

        controller.recording.begin()

        assert backend.start_calls == []
        assert controller.recording.countdown._timer is not None
        assert controller.recording.bar.widget.state() == RecordingBar.COUNTING

        # Mirrors test_overlay.py's own `overlay._delay_timer.timeout.emit()`
        # convention for SNX-50's delayed capture -- firing the signal
        # directly rather than waiting out 3 real seconds.
        timer = controller.recording.countdown._timer
        for _ in range(3):
            timer.timeout.emit()

        assert len(backend.start_calls) == 1
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE

    def test_a_recording_error_is_reported_through_the_tray(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert len(calls) == 1
        assert "boom" in calls[0][1]
        assert controller.recording.state.active is None

    def test_a_recording_error_prints_on_stdout_with_no_tray_available(
        self, make_controller, monkeypatch, capsys
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert "boom" in capsys.readouterr().out

    def test_a_recording_error_removes_the_placeholder_temp_file(self, make_controller):
        backend = FakeRecordingBackend(start_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        # The path handed to `backend.start` is the placeholder tempfile
        # `_on_recording_requested` creates before calling it -- a start
        # that never happened shouldn't leave an empty file behind for
        # ticket 9 to trip over later.
        assert len(backend.start_calls) == 1
        _, path = backend.start_calls[0]
        assert not Path(path).exists()

    def test_a_second_commit_to_record_while_one_is_counting_down_is_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.request(QRectF(0, 0, 100, 100), "3s")
        controller.recording.begin()
        first_timer = controller.recording.countdown._timer
        _record(controller, QRectF(0, 0, 50, 50), "No delay")

        # The second request must not have clobbered the first countdown,
        # nor started a recording of its own.
        assert controller.recording.countdown._timer is first_timer
        assert backend.start_calls == []
        assert len(calls) == 1

        for _ in range(3):
            first_timer.timeout.emit()

        assert len(backend.start_calls) == 1
        assert backend.start_calls[0][0] == QRectF(0, 0, 100, 100)
        # The guard released once the countdown actually fired.
        assert controller.recording.countdown._timer is None

    def test_a_second_commit_to_record_while_one_is_active_is_refused(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        _record(controller, QRectF(0, 0, 100, 100), "No delay")
        active = controller.recording.state.active
        _record(controller, QRectF(0, 0, 50, 50), "No delay")

        assert len(backend.start_calls) == 1
        assert controller.recording.state.active is active
        assert len(calls) == 1


class TestAppControllerRecordingHud:
    """SNX-123 ticket 8: the stop control, elapsed time and tray-icon
    state that come up while a recording is running, and go back down once
    it stops.
    """

    def _start_a_recording(
        self, make_controller, monkeypatch, rect, monitor_geometries=None
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=monitor_geometries,
        )
        _record(controller, rect, "No delay")
        return controller, backend

    def test_capture_hotkey_stops_an_active_recording_instead_of_starting_a_second_one(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        # start_capture() is the single funnel every "the user asked to
        # snip" path goes through (the tray's Snip action, the hotkey, a
        # forwarded --snip request) -- it must stop the recording rather
        # than open a second overlay on top of it.
        controller.start_capture()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert controller.overlay.window is None

    def test_a_second_hotkey_press_mid_stop_is_a_noop(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        # Simulates a second WM_HOTKEY dispatched while `backend.stop()` is
        # still on the stack (see `_stopping_recording`'s own docstring) --
        # a real Windows backend's `stop()` pumps `processEvents()` while
        # it blocks, but nothing here needs a real Windows build to
        # reproduce the same re-entrant shape.
        controller.recording.state.stopping = True

        controller.start_capture()

        assert backend.stop_calls == []
        assert controller.overlay.window is None

    def test_a_second_hud_click_mid_stop_is_a_noop(self, make_controller, monkeypatch):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        # The same re-entrant shape `test_a_second_hotkey_press_mid_stop_is_a_noop`
        # covers for the hotkey path, but reached through the bar's own Stop
        # control rather than through `start_capture()` -- the guard has to
        # hold at both entry points, not just the one `start_capture()`
        # checks.
        #
        # Emitting the signal rather than synthesising a press: the control
        # is what turns a click into `stopClicked`, and the old version of
        # this test called `mousePressEvent(None)`, which the pill got away
        # with only because it ignored its event argument. A real QWidget
        # dereferences it.
        assert controller.recording.bar.widget is not None
        controller.recording.state.stopping = True

        controller.recording.bar.widget.stopClicked.emit()

        assert backend.stop_calls == []

    def test_recording_can_be_stopped_with_no_tray_icon_available(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")

        controller.start_capture()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None

    def test_tray_icon_switches_to_the_recording_state_and_back(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        idle_key = controller.tray._idle_artwork.cacheKey()
        recording_key = controller.tray._recording_artwork.cacheKey()
        # The two icons must actually be distinct artwork, not the same
        # pixmap reused -- otherwise the assertions below would pass
        # vacuously.
        assert idle_key != recording_key

        assert controller.tray.qt.icon().cacheKey() == recording_key

        controller.recording.stop()

        assert controller.tray.qt.icon().cacheKey() == idle_key
        assert backend.stop_calls == [True]

    def test_elapsed_time_updates_the_tray_tooltip_and_hud_label(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        # One `time.monotonic()` call stamps `_recording_started_at`, a
        # second is the tick handler's own immediate call (so a recording
        # stopped inside the first second still showed 0:00 rather than
        # nothing), and a third is the explicit tick below -- 65 real
        # seconds later.
        clock = iter([100.0, 100.0, 165.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(clock))

        _record(controller, QRectF(50, 50, 200, 150), "No delay")

        assert controller.tray.qt.toolTip() == "00:00"
        assert controller.recording.bar.widget is not None
        # The pill names the action, not just the time -- clicking it
        # stops the recording, and nothing used to say so.
        assert controller.recording.bar.widget._clock.text() == "00:00"
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE

        controller.recording.live.tick()

        assert controller.tray.qt.toolTip() == "01:05"
        assert controller.recording.bar.widget._clock.text() == "01:05"

    def test_no_hud_for_a_full_screen_recording(self, make_controller, monkeypatch):
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            None,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )

        assert controller.recording.bar.widget is None

    def test_no_hud_when_there_is_no_room_for_one(self, make_controller, monkeypatch):
        # A tiny desktop with the recorded rect filling it entirely: no
        # side has room for a 150x44 pill plus its margin.
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(0, 0, 100, 100),
            monitor_geometries=[QRectF(0, 0, 100, 100)],
        )

        assert controller.recording.bar.widget is None

    def test_elapsed_time_falls_back_to_stdout_with_no_tray_and_no_hud_room(
        self, make_controller, monkeypatch, capsys
    ):
        # Neither surface is available: no tray to hang a tooltip nobody
        # would see anyway, and (the same tiny, fully-filled desktop
        # `test_no_hud_when_there_is_no_room_for_one` uses) no room for the
        # HUD either. Elapsed time must still show up somewhere rather than
        # nowhere at all -- stdout is the same last-resort `_report_shortcut`
        # already uses for "no tray to hang a message on" (SNX-54).
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: False)
        )
        backend = FakeRecordingBackend()
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 100, 100)],
        )
        clock = iter([100.0, 100.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(clock))

        _record(controller, QRectF(0, 0, 100, 100), "No delay")

        assert controller.recording.bar.widget is None
        assert "0:00" in capsys.readouterr().out

    def test_hud_is_placed_outside_the_recorded_rect(self, make_controller, monkeypatch):
        rect = QRectF(50, 50, 200, 150)
        controller, _backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            rect,
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )

        assert controller.recording.bar.widget is not None
        hud_rect = QRectF(controller.recording.bar.widget.geometry())
        assert not hud_rect.intersects(rect)

    def test_stop_recording_ends_the_live_chrome_but_leaves_the_bar(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        hud = controller.recording.bar.widget
        timer = controller.recording.live.timer
        assert hud is not None
        assert timer is not None

        controller.recording.stop()

        # Everything that says "recording" stops: the clock, the tray
        # tooltip, the red outline round the region.
        assert controller.recording.live.timer is None
        assert not timer.isActive()
        assert controller.tray.qt.toolTip() == ""
        assert controller.recording.chrome.region_frame.is_showing() is False

        # The bar itself stays, saying what was produced and offering to
        # bin it -- see `_show_finished_bar`. It used to vanish here, which
        # left nothing on screen between "stop" and a toast that had
        # already gone.
        assert controller.recording.bar.widget is hud
        assert hud.state() == RecordingBar.DONE
        assert backend.stop_calls == [True]

    def test_the_bar_reads_saving_on_screen_before_the_recorder_is_stopped(
        self, make_controller, monkeypatch
    ):
        # stop() blocks until the file is finished -- seconds, for a paused
        # GNOME recording being joined. Whatever the bar shows when that
        # call begins is what it shows until it ends, so "Saving…" has to
        # have been painted by then, not merely asked for.
        controller, backend = self._start_a_recording(
            make_controller,
            monkeypatch,
            QRectF(50, 50, 200, 150),
            monitor_geometries=[QRectF(0, 0, 1000, 800)],
        )
        hud = controller.recording.bar.widget
        painted = []

        def paint(event):
            painted.append(hud.state())
            RecordingBar.paintEvent(hud, event)

        # On the bar itself, not its class: PySide6 holds on to the
        # override a widget has already been painted with.
        monkeypatch.setattr(hud, "paintEvent", paint)
        seen_when_stop_began = []
        monkeypatch.setattr(
            backend,
            "stop",
            lambda: seen_when_stop_began.append((list(painted), hud._summary.text())),
        )

        controller.recording.stop()

        [(painted_before_stop, text)] = seen_when_stop_began
        assert RecordingBar.SAVING in painted_before_stop
        assert text == "Saving…"
        assert hud.state() == RecordingBar.DONE

    def test_stopping_recording_reports_a_backend_failure_without_raising(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(stop_error=RuntimeError("boom"))
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )

        controller.recording.stop()

        assert len(calls) == 1
        assert "boom" in calls[0][1]
        # Cleared even though the backend call failed -- the visible state
        # and the backend's actual state are reported independently.
        assert controller.recording.state.active is None
        assert controller.recording.state.stopping is False

    def test_stopping_with_nothing_recording_is_a_noop(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        controller.recording.stop()  # must not raise

        assert controller.recording.state.active is None


class _FakeClock:
    """A `time.monotonic` stand-in whose value only moves when a test
    moves it -- unlike a fixed `iter([...])`, every call between two
    explicit `.now =` assignments returns the same reading, so a test does
    not have to hand-count how many times application code happens to call
    `time.monotonic()` for a single moment to stay consistent.
    """

    def __init__(self, start: float = 100.0):
        self.now = start

    def __call__(self) -> float:
        return self.now


class TestAppControllerPauseRecording:
    """#87: the HUD's Pause control, wired to whichever backend
    actually started -- `RecordingBackend.can_pause` decides whether a
    click can do anything, and `pause()`'s own return value decides
    whether a backend that silently ignored the request gets believed.
    """

    def _start_a_recording(self, make_controller, monkeypatch, **backend_kwargs):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(**backend_kwargs)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        return controller, backend

    def test_the_control_is_greyed_when_the_backend_cannot_pause(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=False
        )

        assert controller.recording.bar.widget.pause_control()._enabled is False

    def test_the_control_is_live_when_the_backend_can_pause(
        self, make_controller, monkeypatch
    ):
        controller, _backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )

        assert controller.recording.bar.widget.pause_control()._enabled is True

    def test_clicking_pause_pauses_and_clicking_again_resumes(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.pause_calls == [True]
        assert controller.recording.live.clock.is_paused is True
        # Still LIVE -- Pause is a control within the live state, not a
        # fifth one of its own.
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert controller.recording.bar.widget._pause._label.startswith("Resume")

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.resume_calls == [True]
        assert controller.recording.live.clock.is_paused is False
        assert controller.recording.bar.widget._pause._label == "Pause"

    def test_a_backend_that_silently_ignores_pause_reports_a_toast_and_stays_live(
        self, make_controller, monkeypatch
    ):
        # Qt's own QMediaRecorder.pause() is allowed to do nothing where the
        # backend beneath it can't honour it -- WindowsRecorderBackend.pause()
        # checks recorderState() rather than trusting the call, and this is
        # that check's other half: still recording, said so, never shown as
        # paused.
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True, pause_result=False
        )
        messages = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: messages.append(text))

        controller.recording.bar.widget.pauseClicked.emit()

        assert backend.pause_calls == [True]
        assert controller.recording.live.clock.is_paused is False
        assert controller.recording.bar.widget._pause._label == "Pause"
        assert controller.recording.bar.widget.state() == RecordingBar.LIVE
        assert messages == ["This recording can't be paused."]

    def test_a_click_with_nothing_recording_is_a_noop(self, make_controller):
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )

        controller.recording.live.toggle_pause()  # must not raise

        assert controller.recording.live.clock.is_paused is False

    def test_stopping_while_paused_behaves_exactly_as_it_does_while_live(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.stop()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None

    def test_discarding_while_paused_behaves_exactly_as_it_does_while_live(
        self, make_controller, monkeypatch
    ):
        controller, backend = self._start_a_recording(
            make_controller, monkeypatch, can_pause=True
        )
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.discard()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None


class _PiecesBackend(FakeRecordingBackend):
    """A recorder whose stop() cannot join what it recorded, as the Linux
    one's can fail to (#93): it hands the pieces back instead."""

    can_pause = True

    def __init__(self, parts_dir: Path):
        super().__init__()
        self.parts_dir = parts_dir
        self.discard_calls = []
        self.resume_error: Exception | None = None

    def stop(self):
        self.stop_calls.append(True)
        parts = []
        for index in (1, 2):
            part = self.parts_dir / f"piece{index}.webm"
            part.write_bytes(b"piece %d" % index)
            parts.append(str(part))
        raise RecordingPartsError("could not join", parts)

    def discard(self):
        self.discard_calls.append(True)

    def resume(self):
        if self.resume_error is not None:
            raise self.resume_error
        super().resume()


class TestARecordingInPieces:
    """The Linux recorder's pieces: kept when they cannot be joined,
    deleted as a whole on discard, and a failed resume stops rather than
    leaving nothing to resume."""

    def _start(self, make_controller, monkeypatch, tmp_path):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        parts_dir = tmp_path / "pieces"
        parts_dir.mkdir()
        backend = _PiecesBackend(parts_dir)
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=RecorderRegistry([backend]),
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        _record(controller, QRectF(0, 0, 100, 100), "No delay", "save")
        return controller, backend

    def test_pieces_that_cannot_be_joined_are_each_kept_in_the_recordings_folder(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, _backend = self._start(make_controller, monkeypatch, tmp_path)
        reports = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: reports.append(text))

        controller.recording.stop()

        kept = sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".webm")
        assert len(kept) == 2
        assert kept[0].endswith("(part 1).webm") and kept[1].endswith("(part 2).webm")
        assert "saved separately" in reports[-1]
        assert controller.recording.state.active is None

    def test_discard_asks_the_recorder_to_throw_away_everything(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start(make_controller, monkeypatch, tmp_path)
        controller.recording.bar.widget.pauseClicked.emit()

        controller.recording.discard()

        assert backend.discard_calls == [True]
        assert backend.stop_calls == []

    def test_a_resume_that_fails_stops_and_keeps_what_was_recorded(
        self, make_controller, monkeypatch, tmp_path
    ):
        controller, backend = self._start(make_controller, monkeypatch, tmp_path)
        reports = []
        monkeypatch.setattr(controller.notices, "say", lambda text, picture=None: reports.append(text))
        controller.recording.bar.widget.pauseClicked.emit()
        backend.resume_error = RuntimeError("Shell refused")

        controller.recording.bar.widget.pauseClicked.emit()

        assert any("Resuming the recording failed" in r for r in reports)
        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None


class TestAppControllerElapsedTimeExcludesPausedTime:
    def test_elapsed_freezes_while_paused_and_resumes_where_it_left_off(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(can_pause=True)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        clock = _FakeClock(100.0)
        monkeypatch.setattr(time, "monotonic", clock)

        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        clock.now = 110.0  # 10s of real recording
        assert controller.recording.live.clock.elapsed_text() == "00:10"

        controller.recording.live.toggle_pause()
        clock.now = 114.0  # 4s pass while paused
        assert controller.recording.live.clock.elapsed_text() == "00:10"  # stopped, not moving

        controller.recording.live.toggle_pause()  # resume
        clock.now = 120.0  # 6s more recording
        assert controller.recording.live.clock.elapsed_text() == "00:16"  # 10 + 6, the 4 excluded

        assert backend.pause_calls == [True]
        assert backend.resume_calls == [True]

    def test_several_pause_resume_cycles_all_get_excluded(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        backend = FakeRecordingBackend(can_pause=True)
        registry = RecorderRegistry([backend])
        controller = make_controller(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
            recorder_registry=registry,
            monitor_geometries=[QRectF(0, 0, 800, 600)],
        )
        clock = _FakeClock(0.0)
        monkeypatch.setattr(time, "monotonic", clock)

        _record(controller, QRectF(50, 50, 200, 150), "No delay")
        clock.now = 5.0
        controller.recording.live.toggle_pause()  # pause #1 at 5s recorded
        clock.now = 8.0  # 3s paused
        controller.recording.live.toggle_pause()  # resume
        clock.now = 13.0  # 5s more recording -- 10s recorded
        controller.recording.live.toggle_pause()  # pause #2
        clock.now = 20.0  # 7s paused
        controller.recording.live.toggle_pause()  # resume
        clock.now = 24.0  # 4s more recording -- 14s recorded

        assert controller.recording.live.clock.elapsed_text() == "00:14"


class TestAppControllerRecorderUnavailable:
    """A platform with nothing behind `build_recording_registry()` yet
    (macOS today) must not stop `AppController` from constructing -- the
    same "a failure must not stop the rest" rule
    `run_first_launch_setup`'s own `UnimplementedPlatformError` handling
    already follows for desktop integration, applied here (SNX-122).
    """

    def _raise_unimplemented(self):
        raise platform.UnimplementedPlatformError("macOS", "build_recording_registry")

    def test_construction_survives_an_unimplemented_recording_seam(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "build_recording_registry", self._raise_unimplemented
        )

        controller = AppController(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        try:
            assert controller.recording.recorders is None
        finally:
            controller.tray.qt.hide()

    def test_a_later_commit_to_record_reports_the_remembered_message(self, monkeypatch):
        monkeypatch.setattr(
            platform.current, "build_recording_registry", self._raise_unimplemented
        )
        monkeypatch.setattr(
            QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True)
        )
        controller = AppController(
            BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
            FakeTransport(make_transport_state()),
        )
        calls = []
        monkeypatch.setattr(
            controller.tray.qt, "showMessage", lambda *args, **kwargs: calls.append(args)
        )
        try:
            _record(controller, QRectF(0, 0, 100, 100), "No delay")

            assert len(calls) == 1
            assert "macOS" in calls[0][1]
            assert "build_recording_registry" in calls[0][1]
        finally:
            controller.tray.qt.hide()
