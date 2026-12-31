"""From the joined file to the replay in its folder: moved as it is, or
written through the recording editor's own export where it holds more than
was asked for or a window is to be cut out of it."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QRect, QRectF

from snipux.app.recorder.takes import move_whole
from snipux.i18n import tr
from snipux.replay import Joined, Snapshot, window_in_video

# Less than this much more than asked for is not worth an export.
_SLACK_SECONDS = 1.0

Then = Callable[[Path | None, str | None], None]


def _read_footage(path: Path):
    from snipux.player.footage import read_footage

    return read_footage(path)


def _system_ffmpeg() -> str | None:
    from snipux.player.export import system_ffmpeg

    return system_ffmpeg()


def make_exporter(source: Path, destination: Path, state, crop: QRect | None, footage):
    """The editor's choice of exporter (`Exporting._make_exporter`) for an
    edit that is a trim and a crop and nothing else."""
    from snipux.player.export import ApartExport, FfmpegExporter, Job

    binary = _system_ffmpeg()
    if binary is not None:
        return FfmpegExporter(
            source, destination, state, destination.suffix.lstrip("."),
            muted=False, binary=binary, fps=state.fps, size=footage.size,
            has_sound=footage.has_sound, crop=crop,
        )
    return ApartExport(
        Job(source, destination, state, destination.suffix.lstrip("."), edit={"crop": crop})
    )


class ReplayFinisher:
    def __init__(self, read=_read_footage, exporter=make_exporter, move=move_whole):
        self._read = read
        self._make_exporter = exporter
        self._move = move
        self.exporting = None

    def finish(
        self,
        joined: Joined,
        snapshot: Snapshot,
        window_logical: QRectF | None,
        destination: Path,
        then: Then,
    ) -> None:
        """`window_logical` is the focused window, in absolute logical
        virtual-desktop coordinates, or None for the whole recording.
        `then` is told where the replay is, or why there is none."""
        trim = joined.excess_seconds > _SLACK_SECONDS
        if window_logical is None and not trim:
            self._move_into_place(joined.path, destination, then)
            return
        try:
            footage = self._read(joined.path)
        except ValueError as exc:
            then(None, str(exc))
            return
        crop = None
        if window_logical is not None and snapshot.target is not None:
            crop = window_in_video(window_logical, snapshot.target.rect, footage.size)
        if crop is None and not trim:
            self._move_into_place(joined.path, destination, then)
            return
        self._export(joined, footage, crop, destination, then)

    def _move_into_place(self, source: Path, destination: Path, then: Then) -> None:
        try:
            self._move(source, destination)
        except OSError as exc:
            then(None, tr("Could not save the replay: {problem}", problem=exc))
            return
        then(destination, None)

    def _export(self, joined: Joined, footage, crop, destination: Path, then: Then) -> None:
        from snipux.player.trim import TrimState

        start = min(joined.excess_seconds, footage.duration)
        state = TrimState(
            duration=footage.duration, start=start, end=footage.duration, fps=footage.fps
        )
        exporter = self._make_exporter(joined.path, destination, state, crop, footage)

        def finished(written: str) -> None:
            self.exporting = None
            then(Path(written), None)

        def failed(why: str) -> None:
            self.exporting = None
            then(None, tr("Could not save the replay: {problem}", problem=why))

        exporter.finished.connect(finished)
        exporter.failed.connect(failed)
        self.exporting = exporter
        exporter.start()

    def cancel(self) -> None:
        exporter, self.exporting = self.exporting, None
        if exporter is not None:
            exporter.cancel()
