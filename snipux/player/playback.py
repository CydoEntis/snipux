"""Playing the recording, within what is kept of it."""

from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import QObject, QSize, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaMetaData, QMediaPlayer, QVideoSink

from .canvas import VideoCanvas
from .times import frame_at, mid_frame_ms
from .trim import TrimState


class Playback(QObject):
    """Owns the one `QMediaPlayer` the user actually watches (the probes and
    the exporter each have their own, deliberately -- sharing one would
    make a filmstrip decode fight a playback), shows its frames on the
    canvas and keeps the trim's position up to date."""

    # The length is known, for the first time: before anything is shown.
    opened = Signal()
    lengthChanged = Signal()
    sizeChanged = Signal()
    # The playhead has.
    moved = Signal()
    # Playing, looping or the speed.
    stateChanged = Signal()
    # The first frame of a recording is on screen.
    pictureReady = Signal()
    failed = Signal(str)

    # What the speed chip goes through, one press at a time.
    SPEEDS = ("1", "1.5", "2", "0.5")

    def __init__(
        self, trim: TrimState, canvas: VideoCanvas, parent: QObject | None = None
    ):
        super().__init__(parent)
        self._trim = trim
        self._canvas = canvas
        self.looping = True
        self.speed = "1"
        self._autoplay = False
        # The last cut that was played past, and when.
        self._skipped, self._skipped_at = 0.0, 0.0
        self._sink = QVideoSink(self)
        self.sound = QAudioOutput(self)
        self.player = QMediaPlayer(self)
        self._connect_player()

    def _connect_player(self) -> None:
        self.player.setVideoSink(self._sink)
        self.player.setAudioOutput(self.sound)
        # The ordinary way, so that Qt queues a frame over from the thread
        # that decodes: shown from there, stopping the player deadlocks.
        self._sink.videoFrameChanged.connect(self.on_frame)
        self.player.durationChanged.connect(self.on_duration)
        self.player.positionChanged.connect(self.on_position)
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.metaDataChanged.connect(self._on_metadata)
        self.player.errorOccurred.connect(self._on_error)

    def load(self, path: Path, *, autoplay: bool) -> None:
        self._autoplay = autoplay
        self.player.setSource(QUrl.fromLocalFile(str(path)))

    # -- what the player reports -----------------------------------------

    def _on_error(self, _error, message: str) -> None:
        self.failed.emit(message)

    def _on_state(self, *_state) -> None:
        self.stateChanged.emit()

    def _on_metadata(self) -> None:
        """Adopt the resolution as soon as the container reports it.

        Waiting for the first decoded frame would leave the title bar and
        the canvas badge reading "-" until something was played, and the
        window opens paused.
        """
        size = self.player.metaData().value(QMediaMetaData.Key.Resolution)
        if isinstance(size, QSize) and not size.isEmpty():
            self._canvas.set_source_size(size)
            self.sizeChanged.emit()

        rate = self.player.metaData().value(QMediaMetaData.Key.VideoFrameRate)
        if isinstance(rate, (int, float)) and 1 <= rate <= 120:
            self._trim.fps = float(rate)

    def on_duration(self, milliseconds: int) -> None:
        if milliseconds <= 0:
            return
        trim = self._trim
        first = trim.duration <= 0
        trim.duration = milliseconds / 1000
        if first:
            # A freshly opened recording is untrimmed. Only set the range
            # here, not on every duration signal -- the backend re-reports
            # the duration during playback and that would silently undo a
            # trim the user had already made.
            trim.start = 0.0
            trim.end = trim.duration
            self.opened.emit()
            self._show_first_frame()
        self.lengthChanged.emit()

    def _show_first_frame(self) -> None:
        if self._autoplay:
            self.player.play()
            return
        # A poster frame: the window opens paused, and paused over nothing
        # is a black rectangle with a play badge on it. Pausing before
        # seeking is what makes the backend deliver a frame at all -- a
        # stopped player answers a seek with silence.
        self.player.pause()
        self.player.setPosition(0)

    def on_frame(self, frame) -> None:
        if not frame.isValid():
            return
        image = frame.toImage()
        if image.isNull():
            return
        first = self._canvas.current_frame() is None
        # The frame's own time where it has one: the player's is a little
        # ahead of it while playing.
        at = frame.startTime()
        at = (at / 1000 if at >= 0 else self.player.position()) / 1000
        if not first and self._trim.in_gap(at) and self.is_playing():
            # On its way past what is cut out, which is not watched.
            return
        self._canvas.set_frame(image, at)
        if first:
            self.pictureReady.emit()

    def on_position(self, milliseconds: int) -> None:
        trim, seconds = self._trim, milliseconds / 1000
        # Clamped here rather than trusted to a seek: the handoff's note,
        # and true in practice -- a seek lands on the nearest frame, not on
        # the exact second asked for, so the playhead has to be corrected
        # after the fact or it drifts outside the range being kept.
        if seconds >= trim.span[1] - 0.01:
            if self.is_playing():
                if self.looping and trim.segments:
                    self._seek_to_start()
                    return
                self.player.pause()
            seconds = min(seconds, trim.end)
        elif seconds < trim.start:
            seconds = trim.start
        elif self.is_playing() and trim.in_gap(seconds):
            self._skip_gap(seconds)
            return
        self._move_to(seconds)
        self._pace()

    def _move_to(self, seconds: float) -> None:
        self._trim.position = seconds
        self.moved.emit()

    def _pace(self) -> None:
        """The rate chosen to watch at, times that of the stretch the
        playhead is in: what is played faster in the export is here too."""
        rate = float(self.speed) * self._trim.times_at(self._trim.position)
        if self.player.playbackRate() != rate:
            self.player.setPlaybackRate(rate)

    # -- commands ---------------------------------------------------------

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def has_sound(self) -> bool:
        return bool(self.player.audioTracks())

    def stop(self) -> None:
        self.player.stop()

    def pause(self) -> None:
        self.player.pause()

    def toggle(self) -> None:
        if self.is_playing():
            self.player.pause()
        else:
            if self._trim.position >= self._trim.span[1] - 0.05:
                self._seek_to_start()
            self.player.play()
        self.stateChanged.emit()

    def set_muted(self, muted: bool) -> None:
        self.sound.setMuted(muted)

    def toggle_loop(self) -> None:
        self.looping = not self.looping
        self.stateChanged.emit()

    def cycle_speed(self) -> None:
        at = self.SPEEDS.index(self.speed) if self.speed in self.SPEEDS else -1
        self.set_speed(self.SPEEDS[(at + 1) % len(self.SPEEDS)])

    def set_speed(self, speed: str) -> None:
        self.speed = speed
        self._pace()
        self.stateChanged.emit()

    # -- seeking ----------------------------------------------------------

    def _seek_to_frame(self, frame: int) -> None:
        self.player.setPosition(mid_frame_ms(frame, self._trim.fps))

    def _seek_to_start(self) -> None:
        self._seek_to_frame(frame_at(self._trim.span[0], self._trim.fps))

    def _skip_gap(self, seconds: float) -> None:
        trim = self._trim
        (start,) = [
            last for first, last in trim.gaps if first <= seconds + 0.4 / trim.fps < last
        ]
        # Once: what was on its way before the seek is still reported after.
        now = time.monotonic()
        if self._skipped != start or now - self._skipped_at > 0.5:
            self._skipped, self._skipped_at = start, now
            self._seek_to_frame(frame_at(start, trim.fps))

    def scrub(self, seconds: float) -> None:
        self.player.pause()
        self.player.setPosition(int(seconds * 1000))

    def step(self, direction: int) -> None:
        """One frame back or forward -- of *this* recording's frames.

        Its own rate rather than `tokens.PLAYER_FPS`: that constant is the
        rate recordings are made at by default, not the rate of the file
        open in the window. Stepping a 60 fps recording by 1/30 s moved two
        frames at a time, which makes frame-accurate trimming impossible on
        exactly the recordings someone would bother trimming precisely.
        """
        frame = frame_at(self._trim.position, self._trim.fps) + direction
        self._go_to(frame / self._trim.fps, direction)

    def nudge(self, seconds: float) -> None:
        """That much earlier or later."""
        self._go_to(self._trim.position + seconds, 1 if seconds > 0 else -1)

    def _go_to(self, seconds: float, direction: int) -> None:
        """The frame at `seconds`, or the nearest one on in `direction` that
        is not cut out."""
        self.player.pause()
        trim, fps = self._trim, self._trim.fps
        target = max(trim.start, min(seconds, trim.end))
        for first, last in trim.gaps:
            # Over what is cut out, to the frame after it or before.
            if first <= target + 0.4 / fps < last:
                target = last if direction > 0 else first - 1 / fps
        self._seek_to_frame(frame_at(target, fps))
        self._move_to(target)
