"""A frame of a recording, for it to be recognised by."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, QTimer, QUrl, Signal

from .thumbnails import is_blank, remember_thumbnail, saved_thumbnail


# Where to look when the first frame is black, as a part of the recording.
_FURTHER_ON = 0.3


class Posters(QObject):
    """Decodes one frame of each recording in turn, off a player of its own.

    Failure is silent: a recording with no poster hangs by its name.
    """

    # One has landed in the thumbnail cache.
    made = Signal()
    # A recording's path, and the size of its picture in its own pixels.
    sized = Signal(object, QSize)
    # A recording's path, and how long it runs in milliseconds.
    timed = Signal(object, int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._waiting: list[Path] = []
        self._tried: set[Path] = set()
        self._path: Path | None = None
        self._looked_further = False
        self._player = None

    def make(self, paths: list[Path]) -> None:
        fresh = [p for p in paths if p not in self._tried and saved_thumbnail(p) is None]
        self._tried.update(fresh)
        self._waiting.extend(fresh)
        if self._path is None:
            self._next()

    def stop(self) -> None:
        self._waiting.clear()
        self._path = None
        if self._player is not None:
            self._player.stop()
            self._player.setSource(QUrl())

    def _next(self) -> None:
        if not self._waiting:
            self.stop()
            return
        self._path = self._waiting.pop(0)
        self._looked_further = False
        if self._player is None:
            self._player = self._build_player()
        self._player.setSource(QUrl.fromLocalFile(str(self._path)))

    def _build_player(self):
        # Here, because the tray must not wait for the multimedia module.
        from PySide6.QtMultimedia import QMediaPlayer, QVideoSink

        player = QMediaPlayer(self)
        self._sink = QVideoSink(self)
        player.setVideoSink(self._sink)
        self._loaded = QMediaPlayer.MediaStatus.LoadedMedia
        self._sink.videoFrameChanged.connect(self._on_frame)
        player.mediaStatusChanged.connect(self._on_status)
        player.errorOccurred.connect(self._on_error)
        return player

    def _on_status(self, status) -> None:
        # A paused player delivers the frame it is at, and only that.
        if status == self._loaded:
            if self._path is not None and self._player.duration() > 0:
                self.timed.emit(self._path, self._player.duration())
            self._player.pause()

    def _on_error(self, *_why) -> None:
        self._go_on()

    def _on_frame(self, frame) -> None:
        if self._path is None or not frame.isValid():
            return
        image = frame.toImage()
        if not self._looked_further and self._player.duration() > 0 and is_blank(image):
            self._looked_further = True
            further = int(self._player.duration() * _FURTHER_ON)
            QTimer.singleShot(0, lambda: self._player.setPosition(further))
            return
        remember_thumbnail(self._path, image)
        self.sized.emit(self._path, image.size())
        self.made.emit()
        self._go_on()

    def _go_on(self) -> None:
        # Not from inside the player's own signal, which a new source upsets.
        if self._path is not None:
            self._path = None
            QTimer.singleShot(0, self._next)
