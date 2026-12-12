"""Webcam photo: the first settled picture from the camera becomes the snip."""

from __future__ import annotations

from snipux.app.snip.asked import AskedSnips
from snipux.app.webcam import WebcamPhotoFlow
from snipux.app.webcam.photo import WARM_UP_FRAMES
from tests.camera_fakes import FRONT, plug_in, solid
from tests.overlay_support import qapp  # noqa: F401


class RecordingCaptured:
    def __init__(self):
        self.delivered = []
        self.asked = AskedSnips(saves=None)

    def on_captured(self, image, path, **_):
        self.delivered.append(image)


class RecordingNotices:
    def __init__(self):
        self.said = []

    def say(self, text):
        self.said.append(text)


def _flow(monkeypatch, *cameras):
    sessions = plug_in(monkeypatch, *cameras)
    captured, notices = RecordingCaptured(), RecordingNotices()
    flow = WebcamPhotoFlow(captured, notices)
    return flow, captured, notices, sessions


class TestTheWebcamPhoto:
    def test_the_camera_starts_when_asked(self, monkeypatch, qapp):
        flow, _captured, _notices, sessions = _flow(monkeypatch, FRONT)

        flow.request()

        assert len(sessions) == 1 and sessions[0].started

    def test_the_picture_is_delivered_once_the_camera_has_settled(self, monkeypatch, qapp):
        flow, captured, _notices, sessions = _flow(monkeypatch, FRONT)
        flow.request()

        for _ in range(WARM_UP_FRAMES):
            sessions[0].frame_arrived.emit(solid("#336699"))

        assert len(captured.delivered) == 1

    def test_the_camera_is_released_after_the_picture(self, monkeypatch, qapp):
        flow, _captured, _notices, sessions = _flow(monkeypatch, FRONT)
        flow.request()

        for _ in range(WARM_UP_FRAMES):
            sessions[0].frame_arrived.emit(solid("#336699"))

        assert sessions[0].stopped

    def test_frames_before_the_camera_settles_are_not_kept(self, monkeypatch, qapp):
        flow, captured, _notices, sessions = _flow(monkeypatch, FRONT)
        flow.request()

        for _ in range(WARM_UP_FRAMES - 1):
            sessions[0].frame_arrived.emit(solid("#336699"))

        assert captured.delivered == []

    def test_with_no_camera_the_user_is_told_why(self, monkeypatch, qapp):
        flow, captured, notices, _sessions = _flow(monkeypatch)

        flow.request()

        assert captured.delivered == []
        assert notices.said == ["No camera was found."]
