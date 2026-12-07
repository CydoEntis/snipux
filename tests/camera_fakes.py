"""A camera that is not one: what `camera.devices` is replaced with, so no
test ever opens a real device (conftest's `_no_cameras` refuses to)."""

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QColor, QImage

from snipux.camera import Camera, devices

FRONT = Camera("front-id", "Front camera")
USB = Camera("usb-id", "USB webcam")


class FakeSession(QObject):
    frame_arrived = pyqtSignal(QImage)
    failed = pyqtSignal(str)

    def __init__(self, camera_id):
        super().__init__()
        self.camera_id = camera_id
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True


def solid(colour, width=64, height=48):
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor(colour))
    return image


def plug_in(monkeypatch, *cameras):
    """`cameras` are what the machine has. Returns the sessions opened, in
    order."""
    opened = []

    def open_session(camera_id):
        session = FakeSession(camera_id)
        opened.append(session)
        return session

    monkeypatch.setattr(devices, "list_cameras", lambda: list(cameras))
    monkeypatch.setattr(devices, "open_session", open_session)
    return opened
