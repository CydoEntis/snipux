"""Webcam photo: start the recording camera once the overlay has closed, keep
one of its pictures, and deliver it as a snip.

The camera's first pictures come out dark while its exposure settles, so the
one kept is a few frames in.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtGui import QImage

from snipux import setup_desktop

# shortcut: a fixed frame count rather than a wait for auto-exposure to settle.
WARM_UP_FRAMES = 8


def _new_feed():
    # Imported here, not at launch: the camera stack is loaded only when a
    # webcam photo is actually asked for.
    from snipux.camera.feed import CameraFeed

    return CameraFeed()


class WebcamPhotoFlow:
    def __init__(self, captured, notices, feed_factory: Callable | None = None):
        self._captured = captured
        self._notices = notices
        self._feed_factory = feed_factory or _new_feed
        self._feed = None
        self._frames = 0

    @property
    def is_running(self) -> bool:
        return self._feed is not None

    def request(self) -> None:
        if self._feed is not None:
            return
        feed = self._feed_factory()
        feed.frame_arrived.connect(self._on_frame)
        feed.failed.connect(self._on_failed)
        self._feed, self._frames = feed, 0
        feed.start(setup_desktop.load_recording_camera())

    def _on_frame(self, image: QImage) -> None:
        self._frames += 1
        if self._frames < WARM_UP_FRAMES or self._feed is None:
            return
        feed, self._feed = self._feed, None
        feed.stop()
        self._captured.on_captured(image.copy(), None)

    def _on_failed(self, sentence: str) -> None:
        self._feed = None
        self._notices.say(sentence)
        self._captured.asked.failed(sentence)
