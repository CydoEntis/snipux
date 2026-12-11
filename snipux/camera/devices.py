"""The cameras this computer has, and one of them running, through
QtMultimedia.

The only module in the package that touches QtMultimedia, and only inside
its functions: most people never turn the camera on, and nothing before the
tray is up should wait for the library to load. Tests replace
`list_cameras` and `open_session`, so no test ever opens a real camera.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QImage

from snipux.i18n import tr

# A frame is cut down to this before it leaves the session: the bubble is
# never wider than a few hundred logical pixels, and a 1080p frame scaled
# on every paint is work the UI thread does thirty times a second.
_FRAME_EDGE = 512

# The camera is asked for its smallest picture at least this tall. Webcams
# often open at their largest, and a 4K stream decoded on the UI thread to
# fill a 256px circle costs the recording frames it needs.
_ENOUGH_HEIGHT = 480


@dataclass(frozen=True)
class Camera:
    id: str
    name: str


def list_cameras() -> list[Camera]:
    """Every camera Qt can see, the system's default first."""
    from PySide6.QtMultimedia import QMediaDevices

    devices = sorted(QMediaDevices.videoInputs(), key=lambda device: not device.isDefault())
    return [Camera(_device_id(device), device.description()) for device in devices]


def pick(cameras: list[Camera], camera_id: str) -> Camera | None:
    """The camera that was chosen, or the first there is where that one has
    gone -- a laptop off its dock still has a camera, just not the same one.
    None only when there is none at all."""
    for camera in cameras:
        if camera.id == camera_id:
            return camera
    return cameras[0] if cameras else None


def open_session(camera_id: str) -> CameraSession:
    return CameraSession(camera_id)


def modest_format(formats: list):
    """The smallest of a camera's formats that is still `_ENOUGH_HEIGHT`
    tall, or its largest where none is; None for a camera listing none."""
    if not formats:
        return None
    tall_enough = [f for f in formats if f.resolution().height() >= _ENOUGH_HEIGHT]
    if tall_enough:
        return min(tall_enough, key=lambda f: f.resolution().height())
    return max(formats, key=lambda f: f.resolution().height())


class CameraSession(QObject):
    """One camera running into a video sink: pictures out as `QImage`s, and
    trouble as a sentence."""

    frame_arrived = Signal(QImage)
    failed = Signal(str)

    def __init__(self, camera_id: str):
        super().__init__()
        from PySide6.QtMultimedia import QCamera, QMediaCaptureSession, QVideoSink

        device = _device_for(camera_id)
        if device is None:
            raise OSError(tr("the camera is not connected"))
        self._camera = QCamera(device)
        chosen = modest_format(device.videoFormats())
        if chosen is not None:
            self._camera.setCameraFormat(chosen)
        self._sink = QVideoSink()
        self._capture = QMediaCaptureSession()
        self._capture.setCamera(self._camera)
        self._capture.setVideoSink(self._sink)
        self._sink.videoFrameChanged.connect(self._on_frame)
        self._camera.errorOccurred.connect(self._on_error)

    def start(self) -> None:
        self._camera.start()

    def stop(self) -> None:
        self._sink.videoFrameChanged.disconnect(self._on_frame)
        self._camera.stop()

    def _on_frame(self, frame) -> None:
        image = frame.toImage()
        if image.isNull():
            return
        if min(image.width(), image.height()) <= _FRAME_EDGE:
            self.frame_arrived.emit(image)
            return
        self.frame_arrived.emit(image.scaled(
            QSize(_FRAME_EDGE, _FRAME_EDGE),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        ))

    def _on_error(self, _error, message: str) -> None:
        self.failed.emit(message or tr("it reported an error"))


def _device_id(device) -> str:
    return bytes(device.id()).decode("utf-8", "replace")


def _device_for(camera_id: str):
    from PySide6.QtMultimedia import QMediaDevices

    for device in QMediaDevices.videoInputs():
        if _device_id(device) == camera_id:
            return device
    return None
