"""An MP4 without ffmpeg."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRect, QTimer
from PySide6.QtGui import QImage

from .... import log
from ....shapes import Shape
from ...closeups.path import ViewPath
from ...trim import TrimState
from ..decoded import DecodedExport
from .recorder import FINISH_TIMEOUT_S, Mp4Recorder
from .sound import SoundFeed
from ....i18n import tr


class Mp4Exporter(DecodedExport):
    """Writes the trimmed range out as a new file. Never touches the source.

    Every frame's timestamp is rebased so the output starts at zero rather
    than at the in-point. Sound comes through `SoundFeed`, and only where
    there is some: an audio input attached and never fed stops the recorder
    finishing the file.
    """

    def __init__(
        self,
        source: Path,
        destination: Path,
        state: TrimState,
        *,
        muted: bool,
        quality: str = "balanced",
        marks: list[Shape] = (),
        crop: QRect | None = None,
        views: ViewPath | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(
            source, destination, state, marks=marks, crop=crop, views=views, parent=parent
        )
        self._path = source
        self._muted = muted
        self._last_us = -1
        self._recorder = Mp4Recorder(self._part, self, quality=quality)
        self._recorder.started.connect(self._on_recording)
        self._recorder.drained.connect(self._on_drained)
        self._recorder.closed.connect(self._on_closed)
        self._recorder.failed.connect(self._fail)
        self._sound: SoundFeed | None = None
        # Play is held for the source, and for whether it has sound.
        self._sound_settled = muted

    def start(self) -> None:
        self._recorder.open()
        # `record()` deliberately not called yet: the frame rate and the
        # resolution are only known after the source has loaded and
        # delivered a frame.
        super().start()
        if not self._muted:
            kept = self._kept
            self._sound = SoundFeed(
                self._path, kept.start, kept.end, self,
                gaps=kept.gaps, stretches=kept.stretches,
            )
            self._sound.settled.connect(self._on_sound_settled)
            self._sound.finished.connect(self._recorder.drain)
            self._sound.start()

    def _on_sound_settled(self, has_sound: bool) -> None:
        if self._done:
            return
        if has_sound:
            self._recorder.expect_sound()
        else:
            self._sound = None
        self._sound_settled = True
        self._play()

    def _on_loaded(self) -> None:
        self._recorder.set_rate(self._source.fps)
        self._play()

    def _play(self) -> None:
        if self._source.is_loaded and self._sound_settled:
            self._source.play()

    def _on_recording(self) -> None:
        if self._recorder.audio_input is not None:
            self._sound.feed(self._recorder.audio_input)

    # -- frames --------------------------------------------------------------

    def _behind(self) -> int:
        return self._recorder.waiting

    def _pump(self) -> None:
        super()._pump()
        self._recorder.drain()

    def _write(self, position: float, image: QImage) -> bool:
        offset_us = int(self._kept.offset(position) * 1_000_000)
        if offset_us <= self._last_us:
            # A seek delivers the frame it lands on twice over.
            return False
        self._last_us = offset_us
        return self._recorder.add(self._inked(image, position), offset_us)

    def _on_drained(self) -> None:
        self._source.keep_pace()
        self._tell()
        # Only once every frame is in, and all of the sound. Stopping with
        # frames still queued left them out, and the end of the clip with
        # them.
        if (
            self._stop_requested
            and not self._done
            and not self._recorder.is_closing
            and not self._recorder.waiting
            and (self._sound is None or self._sound.done)
        ):
            self._close()

    # -- finishing -------------------------------------------------------------

    def _finish_writing(self) -> None:
        # A recorder that has stopped taking sound is not waited on for ever.
        self._sound_timer = QTimer(self)
        self._sound_timer.setSingleShot(True)
        self._sound_timer.setInterval(round(FINISH_TIMEOUT_S * 1000))
        self._sound_timer.timeout.connect(self._give_up_on_sound)
        self._sound_timer.start()

    def _give_up_on_sound(self) -> None:
        if self._sound is not None and not self._sound.done:
            log.note("Note: an export's sound was cut short: the recorder took no more")
            self._sound.stop()
            self._recorder.drain()

    def _close(self) -> None:
        if not self._recorder.has_started:
            self._fail(tr("there was nothing in that range to export"))
            return
        self._recorder.close()

    def _on_closed(self) -> None:
        self._announce(self._recorder.written)

    def _unfinished(self) -> set[Path]:
        return {self._part, self._recorder.written}

    def _shut_down(self) -> None:
        self._source.stop()
        if self._sound is not None:
            self._sound.stop()
        self._recorder.stop()
        super()._shut_down()
