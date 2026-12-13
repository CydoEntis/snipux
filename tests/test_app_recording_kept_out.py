"""The recording bar where the OS keeps it out of the recording (Windows'
WDA_EXCLUDEFROMCAPTURE): it stays on the recorded monitor, over what is
filmed, instead of going to another monitor or away altogether.

Reported from a full-screen game on a desk with a second monitor above the
primary: no Stop anywhere the user was looking.
"""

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
from snipux import platform, setup_desktop
from snipux.capture import BackendRegistry
from snipux.recording import RecorderRegistry

# The primary, and a second monitor above it: negative y.
PRIMARY = QRectF(0, 0, 1920, 1080)
ABOVE = QRectF(0, -1080, 1920, 1080)


def _recording(make_controller, monkeypatch, rect, *, kept_out, monitors=(PRIMARY, ABOVE)):
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    monkeypatch.setattr(platform.current, "exclude_from_capture", lambda widget: kept_out)
    raised = []
    monkeypatch.setattr(platform.current, "keep_on_top", raised.append)
    said = []
    controller = make_controller(
        BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
        FakeTransport(make_transport_state()),
        recorder_registry=RecorderRegistry([FakeRecordingBackend()]),
        monitor_geometries=list(monitors),
    )
    monkeypatch.setattr(
        controller.notices, "say", lambda text, picture=None: said.append(text)
    )
    _record(controller, rect)
    return controller, raised, said


def _bar_rect(controller) -> QRectF:
    return QRectF(controller.recording.bar.widget.geometry())


class TestKeptOutOfTheRecording:
    def test_a_whole_monitor_keeps_its_bar_on_that_monitor(self, make_controller, monkeypatch):
        controller, _raised, said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=True
        )

        assert controller.recording.bar.widget is not None
        assert controller.recording.bar.widget.isVisible()
        bar = _bar_rect(controller)
        # On the monitor being recorded, at its top, not on the one above.
        assert PRIMARY.contains(bar)
        assert bar.top() < PRIMARY.center().y()
        assert said == []

    def test_a_region_with_room_below_it_still_has_its_bar_below(
        self, make_controller, monkeypatch
    ):
        region = QRectF(100, 100, 400, 300)
        controller, _raised, _said = _recording(
            make_controller, monkeypatch, region, kept_out=True
        )

        bar = _bar_rect(controller)
        assert not bar.intersects(region)
        assert bar.top() > region.bottom()

    def test_it_stays_while_the_region_is_followed(self, make_controller, monkeypatch):
        controller, _raised, _said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=True
        )

        assert controller.recording.bar.follow(PRIMARY) is True

    def test_each_tick_puts_it_back_in_front(self, make_controller, monkeypatch):
        controller, raised, _said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=True
        )
        raised.clear()

        controller.recording.live.tick()

        assert raised == [controller.recording.bar.widget]

    def test_a_recording_of_no_particular_rect_keeps_it_too(
        self, make_controller, monkeypatch
    ):
        controller, _raised, _said = _recording(
            make_controller, monkeypatch, None, kept_out=True, monitors=(PRIMARY,)
        )

        assert controller.recording.bar.widget is not None


class TestNotKeptOut:
    """Where the OS cannot keep it out, today's placement stands: beside the
    recording, on another monitor, or nowhere."""

    def test_a_whole_monitor_sends_it_to_the_other_monitor(self, make_controller, monkeypatch):
        controller, _raised, _said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=False
        )

        assert ABOVE.contains(_bar_rect(controller))

    def test_one_monitor_has_no_bar_and_says_how_to_stop(self, make_controller, monkeypatch):
        monkeypatch.setattr(setup_desktop, "load_record_shortcut", lambda cd=None: "Control+Alt+R")
        controller, _raised, said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=False, monitors=(PRIMARY,)
        )

        assert controller.recording.bar.widget is None
        # The record shortcut, which stops a recording as the snip one does.
        assert len(said) == 1
        assert setup_desktop.human_shortcut("Control+Alt+R") in said[0]


class TestTheShortcutsStopIt:
    def test_the_record_shortcut_stops_a_running_recording(self, make_controller, monkeypatch):
        controller, _raised, _said = _recording(
            make_controller, monkeypatch, PRIMARY, kept_out=True
        )
        backend = controller.recording.state.active.backend

        controller.start_recording_capture()

        assert backend.stop_calls == [True]
        assert controller.recording.state.active is None
        assert controller.overlay.window is None
