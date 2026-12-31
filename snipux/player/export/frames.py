"""The frames of a recording, decoded for an export."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, QSize, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QMediaMetaData, QMediaPlayer, QVideoSink

from ...design import tokens
from .kept import KeptRange
from ...i18n import tr


class FrameSource(QObject):
    """The pictures of `kept`, each with its time in the source, in
    `pending` until they are taken.

    The range is played far faster than real time: the player hands over
    every frame it decodes however late it is, so the rate asked for is only
    a ceiling and what is slowest -- the decoder, or the encoder -- sets the
    pace. Where that is the encoder, playing stops until it has caught up:
    `behind` says how many frames are taken and not yet written, and
    `keep_pace` is to be called whenever that has changed.
    """

    # Once: the source is open, and its rate known.
    loaded = Signal()
    # There is something in `pending`, or never will be again (`ended`).
    # QMediaRecorder refuses everything -- record(), its settings,
    # sendVideoFrame() -- when it is touched from anywhere but the thread it
    # lives on, and a frame is decoded on another. Qt queues
    # `videoFrameChanged` across to `on_frame`, and that must stay so: a
    # slot run on the decoder's own thread deadlocks with the first call
    # here that waits for that thread to stop.
    arrived = Signal()
    failed = Signal(str)

    # From faster than most things decode, down to what is worth the pauses.
    PLAY_RATE = 16.0
    SLOWEST_RATE = 2.0
    # And for how large a picture the fastest still is. What is on its way
    # when the player is paused all arrives: at 16 times, 200 frames of a
    # 2560x1440 recording, which is 3 GB.
    _FASTEST_FOR = 500_000

    def __init__(
        self,
        path: Path,
        kept: KeptRange,
        *,
        behind: Callable[[], int],
        wants: Callable[[float], bool],
        hold_at: int,
        go_on_at: int,
        slows_down: bool = True,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._path = path
        self._kept = kept
        self._behind = behind
        self._wants = wants
        # Frames decoded and not yet written: the clip is paused at the
        # first, and goes on at the second.
        self._hold_at, self._go_on_at = hold_at, go_on_at
        self.player: QMediaPlayer | None = None
        self.pending: list[tuple[float, QImage]] = []
        self.ended = False
        self.is_loaded = False
        self.fps = float(tokens.PLAYER_FPS)
        self._stopped = False
        self._rate = self.PLAY_RATE
        self._waiting = False           # paused for what is written to catch up
        # Whether each pause also halves the rate: see `keep_pace`.
        self._slows_down = slows_down

    def open(self) -> None:
        self._sink = QVideoSink(self)
        self.player = QMediaPlayer(self)
        self.player.setVideoSink(self._sink)
        # No QAudioOutput: exporting must not play the clip out loud.
        self._sink.videoFrameChanged.connect(self.on_frame)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)
        self.player.setSource(QUrl.fromLocalFile(str(self._path)))

    def play(self) -> None:
        self.player.setPlaybackRate(self._rate)
        self.player.setPosition(int(self._kept.start * 1000))
        self.player.play()

    def halt(self) -> None:
        """There is nothing more to decode."""
        self.player.stop()

    def stop(self) -> None:
        """And nothing more to take."""
        self._stopped = True
        self.pending.clear()
        self.halt()

    def keep_pace(self) -> None:
        """Pause the source while more is decoded than written, and not a
        moment longer. Never by holding up the thread that decodes: every
        call that stops a player waits for that thread, with the one lock
        its Python slots need."""
        if self._stopped or self.ended:
            return
        behind = self._behind() + len(self.pending)
        if not self._waiting and behind >= self._hold_at:
            self._waiting = True
            self.player.pause()
            # It goes on delivering for a moment after that, and what it
            # delivers then is held: less of it, the less far ahead it runs.
            # Not for a taker that wants only a few frames a second, which
            # holds few, and would be left decoding at a crawl.
            if self._slows_down:
                self._rate = max(self.SLOWEST_RATE, self._rate / 2)
                self.player.setPlaybackRate(self._rate)
        elif self._waiting and behind <= self._go_on_at:
            self._waiting = False
            self.player.play()

    # -- what the player reports -------------------------------------------

    def _on_error(self, *_args) -> None:
        self.failed.emit(self.player.errorString() or tr("the source could not be read"))

    def _on_status(self, status) -> None:
        if self._stopped:
            return
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            # Once: a seek reports it again.
            if not self.is_loaded:
                self.is_loaded = True
                self._adopt_rate()
                self.loaded.emit()
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._end()

    def _adopt_rate(self) -> None:
        rate = self.player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        if isinstance(rate, (int, float)) and rate > 0:
            self.fps = float(rate)
        size = self.player.metaData().value(QMediaMetaData.Key.Resolution)
        if isinstance(size, QSize) and not size.isEmpty():
            pixels = size.width() * size.height()
            fastest = self.PLAY_RATE * self._FASTEST_FOR / pixels
            self._rate = max(self.SLOWEST_RATE, min(self.PLAY_RATE, fastest))

    def _end(self) -> None:
        self.ended = True
        self.arrived.emit()

    def on_frame(self, frame) -> None:
        """Copies pixels out and hands them over; nothing else. Everything
        that talks to the recorder happens once they have `arrived`."""
        if self._stopped or self.ended or not frame.isValid():
            return
        # The frame's own timestamp, not the player's position: the player
        # is a few frames ahead of whatever is being handed over here, and
        # a trim cut against the wrong one lands early.
        position = frame.startTime() / 1_000_000
        kept, fps = self._kept, self.fps
        if kept.is_before(position, fps):
            return
        if kept.is_after(position, fps):
            self._end()
            return
        if kept.in_gap(position, fps) or kept.skips(position, fps):
            return
        if not self._wants(position):
            return
        image = frame.toImage().convertToFormat(QImage.Format.Format_RGB32)
        if image.isNull():
            return
        # Copied out because the sink owns the buffer behind a delivered
        # frame and reuses it the moment this handler returns -- holding one
        # for later reads memory the decoder has moved on from, which
        # crashed the process outright rather than merely corrupting a frame.
        self.pending.append((position, image.copy()))
        # Here as well as where one is written: the frames already on their
        # way are all taken before the first of them is.
        self.keep_pace()
        self.arrived.emit()
