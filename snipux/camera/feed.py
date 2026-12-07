"""The picture the bubble shows: the chosen camera, found, started, and
watched for the ways a camera fails without saying so."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QImage

from snipux.i18n import tr

from . import devices

# How long a started camera may take to send its first picture: generous,
# since a webcam starting cold can take a few seconds. A camera that another program
# holds, or that Windows' privacy settings block, often never errors at all
# and just sends nothing, and this is the only way to tell.
FIRST_FRAME_MS = 8000


class CameraFeed(QObject):
    """`failed` says what went wrong, once, in words for the user; the feed
    has stopped by then."""

    frame_arrived = Signal(QImage)
    failed = Signal(str)

    def __init__(self):
        super().__init__()
        self._session = None
        self._has_pictures = False
        self._watchdog = QTimer(self)
        self._watchdog.setSingleShot(True)
        self._watchdog.setInterval(FIRST_FRAME_MS)
        self._watchdog.timeout.connect(self._on_silent)

    @property
    def is_running(self) -> bool:
        return self._session is not None

    def start(self, camera_id: str) -> None:
        """Start the camera `camera_id`, or another where that one has gone."""
        camera = devices.pick(devices.list_cameras(), camera_id)
        if camera is None:
            self.failed.emit(tr("No camera was found."))
            return
        try:
            session = devices.open_session(camera.id)
        except Exception as exc:  # noqa: BLE001 - any failure here is "no camera", never a crash
            self.failed.emit(tr("The camera could not be started: {reason}.", reason=exc))
            return
        session.frame_arrived.connect(self._on_frame)
        session.failed.connect(self._on_error)
        self._session = session
        self._has_pictures = False
        self._watchdog.start()
        session.start()

    def stop(self) -> None:
        self._watchdog.stop()
        session, self._session = self._session, None
        if session is not None:
            session.frame_arrived.disconnect(self._on_frame)
            session.failed.disconnect(self._on_error)
            session.stop()

    def _on_frame(self, image: QImage) -> None:
        if not self._has_pictures:
            self._has_pictures = True
            self._watchdog.stop()
        self.frame_arrived.emit(image)

    def _on_error(self, message: str) -> None:
        self._fail(tr("The camera stopped: {reason}.", reason=message))

    def _on_silent(self) -> None:
        self._fail(tr(
            "The camera sent no picture. Another app may be using it, or "
            "your privacy settings may block it."
        ))

    def _fail(self, sentence: str) -> None:
        if self._session is None:
            return
        self.stop()
        self.failed.emit(sentence)
