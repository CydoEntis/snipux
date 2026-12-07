"""The camera bubble through the recording flow, with the camera faked."""

from pathlib import Path

from PySide6.QtCore import QPoint, QRectF

from app_support import (
    FakeCaptureBackend,
    FakeRecordingBackend,
    FakeTransport,
    _assume_integration_points_here,  # noqa: F401
    _assume_setup_already_ran,  # noqa: F401
    _assume_updates_checked_today,  # noqa: F401
    _recording_folders_of_their_own,  # noqa: F401
    _recordings_land_in_a_temp_folder,  # noqa: F401
    _windows_land_where_they_are_put,  # noqa: F401
    make_capture_frame,
    make_controller,  # noqa: F401
    make_transport_state,
    qapp,  # noqa: F401
)
from camera_fakes import FRONT, USB, plug_in, solid
from snipux import platform, setup_desktop
from snipux.app.recorder import menus
from snipux.camera.placement import MARGIN
from snipux.capture import BackendRegistry
from snipux.flowbars import FlowMenu
from snipux.recording import RecorderRegistry

REGION = QRectF(100, 100, 600, 400)


def _controller(make_controller, backend=None):
    return make_controller(
        BackendRegistry([FakeCaptureBackend(make_capture_frame())]),
        FakeTransport(make_transport_state()),
        recorder_registry=RecorderRegistry([backend or FakeRecordingBackend()]),
        monitor_geometries=[QRectF(0, 0, 1280, 800)],
    )


def _hear(monkeypatch, controller):
    said = []
    monkeypatch.setattr(
        controller.notices, "say", lambda text, picture=None: said.append(text)
    )
    return said


def _menus_opened(monkeypatch):
    """Each camera menu built, never shown."""
    opened = []

    class KeptFlowMenu(FlowMenu):
        def __init__(self, rows, *args, **kwargs):
            super().__init__(rows, *args, **kwargs)
            self.rows = rows
            self.footnote = kwargs.get("footnote", "")
            opened.append(self)

        def open_clear_of(self, *args, **kwargs):
            pass

    monkeypatch.setattr(menus, "FlowMenu", KeptFlowMenu)
    return opened


class TestOffByDefault:
    def test_no_bubble_and_no_camera_opened(self, make_controller, monkeypatch):
        opened = plug_in(monkeypatch, FRONT)
        controller = _controller(make_controller)

        controller.recording.request(REGION, "No delay")

        assert controller.recording.camera.bubble is None
        assert opened == []

    def test_the_bar_offers_it_and_says_it_is_off(self, make_controller):
        controller = _controller(make_controller)

        controller.recording.request(REGION, "No delay")

        control = controller.recording.bar.widget.camera_control()
        assert not control.isHidden()
        assert control.toolTip() == "Camera: Off"


class TestChoosing:
    def test_the_menu_lists_off_and_every_camera(self, make_controller, monkeypatch):
        plug_in(monkeypatch, FRONT, USB)
        opened = _menus_opened(monkeypatch)
        controller = _controller(make_controller)
        controller.recording.request(REGION, "No delay")

        controller.recording.menus.open_camera()

        assert [row[:2] for row in opened[0].rows] == [
            ("", "Off"), (FRONT.id, FRONT.name), (USB.id, USB.name),
        ]

    def test_with_no_camera_the_menu_says_so(self, make_controller, monkeypatch):
        opened = _menus_opened(monkeypatch)
        controller = _controller(make_controller)
        controller.recording.request(REGION, "No delay")

        controller.recording.menus.open_camera()

        labels = {row[1]: row[4] for row in opened[0].rows}
        assert labels["No camera found"]

    def test_choosing_one_shows_the_bubble_at_once_and_remembers_it(
        self, make_controller, monkeypatch
    ):
        sessions = plug_in(monkeypatch, FRONT, USB)
        opened = _menus_opened(monkeypatch)
        controller = _controller(make_controller)
        controller.recording.request(REGION, "No delay")
        controller.recording.menus.open_camera()

        opened[0].chosen.emit(USB.id)

        camera = controller.recording.camera
        assert camera.bubble is not None and camera.bubble.isVisible()
        assert [session.camera_id for session in sessions] == [USB.id]
        assert setup_desktop.load_recording_camera() == USB.id
        assert controller.recording.bar.widget.camera_control().toolTip() == (
            f"Camera: {USB.name}"
        )
        assert _controller(make_controller).recording.camera.chosen() == USB.id

    def test_choosing_off_takes_it_down(self, make_controller, monkeypatch):
        sessions = plug_in(monkeypatch, FRONT)
        setup_desktop.save_recording_camera(FRONT.id)
        opened = _menus_opened(monkeypatch)
        controller = _controller(make_controller)
        controller.recording.request(REGION, "No delay")
        controller.recording.menus.open_camera()

        opened[0].chosen.emit("")

        assert controller.recording.camera.bubble is None
        assert sessions[0].stopped
        assert setup_desktop.load_recording_camera() == ""

    def test_where_windows_cannot_be_placed_the_menu_says_so(
        self, make_controller, monkeypatch
    ):
        monkeypatch.setattr(platform.current, "places_windows", lambda: False)
        opened = _menus_opened(monkeypatch)
        controller = _controller(make_controller)
        controller.recording.request(REGION, "No delay")

        controller.recording.menus.open_camera()

        assert "cover" in opened[0].footnote


class TestDuringARecording:
    def _with_camera(self, make_controller, monkeypatch, backend=None):
        sessions = plug_in(monkeypatch, FRONT)
        setup_desktop.save_recording_camera(FRONT.id)
        return _controller(make_controller, backend), sessions

    def test_shown_mirrored_in_the_corner_of_the_region_when_armed(
        self, make_controller, monkeypatch
    ):
        controller, _sessions = self._with_camera(make_controller, monkeypatch)

        controller.recording.request(REGION, "No delay")

        bubble = controller.recording.camera.bubble
        assert bubble.is_mirrored
        assert bubble.pos() == QPoint(
            round(REGION.left()) + MARGIN,
            round(REGION.bottom()) - MARGIN - bubble.height(),
        )

    def test_it_follows_a_reframed_region_until_it_is_moved(
        self, make_controller, monkeypatch
    ):
        controller, _sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")
        bubble = controller.recording.camera.bubble

        controller.recording.reframe(QRectF(300, 150, 600, 400))
        followed = QPoint(bubble.pos())
        bubble.move(20, 20)
        controller.recording.reframe(REGION)

        assert followed.x() == 300 + MARGIN
        assert bubble.pos() == QPoint(20, 20)

    def test_it_is_left_in_the_recording(self, make_controller, monkeypatch):
        controller, _sessions = self._with_camera(make_controller, monkeypatch)
        excluded = []
        monkeypatch.setattr(
            platform.current, "exclude_from_capture",
            lambda widget: excluded.append(widget) or True,
        )

        controller.recording.request(REGION, "No delay")
        controller.recording.begin()

        assert controller.recording.state.active is not None
        assert controller.recording.camera.bubble.isVisible()
        assert controller.recording.camera.bubble not in excluded
        controller.recording.stop()

    def test_stopping_takes_it_down_and_stops_the_camera(
        self, make_controller, monkeypatch
    ):
        controller, sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")
        controller.recording.begin()
        Path(controller.recording.state.active.path).write_bytes(b"the take")

        controller.recording.stop()

        assert controller.recording.camera.bubble is None
        assert sessions[0].stopped

    def test_cancelling_takes_it_down(self, make_controller, monkeypatch):
        controller, sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")

        controller.recording.cancel()

        assert controller.recording.camera.bubble is None
        assert sessions[0].stopped

    def test_pictures_reach_the_bubble(self, make_controller, monkeypatch):
        controller, sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")

        bubble = controller.recording.camera.bubble
        sessions[0].frame_arrived.emit(solid("#ff0000"))

        middle = bubble.grab().toImage().scaled(bubble.size()).pixelColor(
            bubble.width() // 2, bubble.height() // 2
        )
        assert middle.red() > 200 and middle.green() < 60

    def test_its_size_and_mirror_are_remembered(self, make_controller, monkeypatch):
        controller, _sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")
        bubble = controller.recording.camera.bubble

        bubble.size_chosen.emit("large")
        bubble.mirror_toggled.emit(False)

        assert setup_desktop.load_camera_bubble_size() == "large"
        assert setup_desktop.load_camera_mirror() is False
        assert not bubble.is_mirrored and bubble.size_name == "large"

    def test_turning_it_off_from_the_bubble_turns_it_off(self, make_controller, monkeypatch):
        controller, _sessions = self._with_camera(make_controller, monkeypatch)
        controller.recording.request(REGION, "No delay")

        controller.recording.camera.bubble.turned_off.emit()

        assert controller.recording.camera.bubble is None
        assert setup_desktop.load_recording_camera() == ""
        assert controller.recording.bar.widget.camera_control().toolTip() == "Camera: Off"


class TestWhenTheCameraFails:
    def test_no_camera_is_said_and_the_recording_goes_on(self, make_controller, monkeypatch):
        plug_in(monkeypatch)
        setup_desktop.save_recording_camera(FRONT.id)
        backend = FakeRecordingBackend()
        controller = _controller(make_controller, backend)
        said = _hear(monkeypatch, controller)

        controller.recording.request(REGION, "No delay")
        controller.recording.begin()

        assert said == ["No camera was found. Recording without the camera."]
        assert controller.recording.camera.bubble is None
        assert len(backend.start_calls) == 1
        assert controller.recording.state.active is not None
        controller.recording.stop()

    def test_a_camera_failing_mid_recording_does_not_stop_it(
        self, make_controller, monkeypatch
    ):
        sessions = plug_in(monkeypatch, FRONT)
        setup_desktop.save_recording_camera(FRONT.id)
        controller = _controller(make_controller)
        said = _hear(monkeypatch, controller)
        controller.recording.request(REGION, "No delay")
        controller.recording.begin()

        sessions[0].failed.emit("Camera access denied")

        assert said == [
            "The camera stopped: Camera access denied. Recording without the camera."
        ]
        assert controller.recording.camera.bubble is None
        assert controller.recording.state.active is not None
        # Still chosen: a camera that failed once may work next time.
        assert setup_desktop.load_recording_camera() == FRONT.id
        controller.recording.stop()
