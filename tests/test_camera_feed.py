from PySide6.QtTest import QTest

from app_support import qapp  # noqa: F401
from camera_fakes import FRONT, USB, plug_in, solid
from snipux.camera import CameraFeed, devices, feed


def _watched(camera_feed):
    frames, failures = [], []
    camera_feed.frame_arrived.connect(frames.append)
    camera_feed.failed.connect(failures.append)
    return frames, failures


class TestStarting:
    def test_starts_the_chosen_camera_and_passes_its_pictures_on(self, qapp, monkeypatch):
        opened = plug_in(monkeypatch, FRONT, USB)
        camera_feed = CameraFeed()
        frames, failures = _watched(camera_feed)

        camera_feed.start(USB.id)
        opened[0].frame_arrived.emit(solid("#00ff00"))

        assert [session.camera_id for session in opened] == [USB.id]
        assert opened[0].started
        assert len(frames) == 1 and failures == []

    def test_a_camera_that_has_gone_falls_back_to_one_that_is_there(self, qapp, monkeypatch):
        opened = plug_in(monkeypatch, FRONT)

        CameraFeed().start("unplugged")

        assert [session.camera_id for session in opened] == [FRONT.id]

    def test_no_camera_at_all_is_said_plainly(self, qapp, monkeypatch):
        plug_in(monkeypatch)
        camera_feed = CameraFeed()
        _frames, failures = _watched(camera_feed)

        camera_feed.start(FRONT.id)

        assert failures == ["No camera was found."]
        assert not camera_feed.is_running

    def test_a_camera_that_will_not_open_is_a_failure_not_a_crash(self, qapp, monkeypatch):
        def refuse(camera_id):
            raise OSError("permission denied")

        monkeypatch.setattr(devices, "list_cameras", lambda: [FRONT])
        monkeypatch.setattr(devices, "open_session", refuse)
        camera_feed = CameraFeed()
        _frames, failures = _watched(camera_feed)

        camera_feed.start(FRONT.id)

        assert failures == ["The camera could not be started: permission denied."]


class TestFailingLater:
    def test_an_error_from_the_camera_stops_it_and_says_why(self, qapp, monkeypatch):
        opened = plug_in(monkeypatch, FRONT)
        camera_feed = CameraFeed()
        _frames, failures = _watched(camera_feed)
        camera_feed.start(FRONT.id)

        opened[0].failed.emit("device busy")

        assert failures == ["The camera stopped: device busy."]
        assert opened[0].stopped and not camera_feed.is_running

    def test_a_camera_that_sends_nothing_is_given_up_on(self, qapp, monkeypatch):
        monkeypatch.setattr(feed, "FIRST_FRAME_MS", 20)
        opened = plug_in(monkeypatch, FRONT)
        camera_feed = CameraFeed()
        _frames, failures = _watched(camera_feed)
        camera_feed.start(FRONT.id)

        QTest.qWait(150)

        assert len(failures) == 1 and "sent no picture" in failures[0]
        assert opened[0].stopped

    def test_one_that_sends_a_picture_in_time_is_not(self, qapp, monkeypatch):
        monkeypatch.setattr(feed, "FIRST_FRAME_MS", 50)
        opened = plug_in(monkeypatch, FRONT)
        camera_feed = CameraFeed()
        _frames, failures = _watched(camera_feed)
        camera_feed.start(FRONT.id)

        opened[0].frame_arrived.emit(solid("#00ff00"))
        QTest.qWait(150)

        assert failures == []
        camera_feed.stop()

    def test_stopping_stops_the_camera(self, qapp, monkeypatch):
        opened = plug_in(monkeypatch, FRONT)
        camera_feed = CameraFeed()
        camera_feed.start(FRONT.id)

        camera_feed.stop()

        assert opened[0].stopped and not camera_feed.is_running
