"""Cutting a recording and writing what is kept to a new file, with no window:
the recording editor's own edit, silence finder and exporters, driven from
here. The source is never written over -- `Edit.destination` names a file
beside it that is not taken, as the editor's Export does."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QEventLoop, QTimer

from ..toolbox import ToolError
from .footage import Footage, read_footage
from .recent import remember

FORMATS = ("mp4", "webm", "gif", "m4a")
# Exports end by themselves, as fast as the machine encodes; this only bounds
# one that has hung, so the AI tool is not left waiting for ever.
EXPORT_SECONDS = 30 * 60
# Reading the sound of an hour's recording takes well under this.
LISTENING_SECONDS = 10 * 60


def _needs_ffmpeg(what: str) -> str:
    return (
        f"{what} needs ffmpeg, which this computer does not have. Ask the user to "
        "install it (Snipux uses it when it is there, and needs nothing else), or "
        "write an mp4 or a gif instead."
    )


@dataclass
class Clip:
    """A recording opened for editing: the editor's `Edit` of it, untrimmed
    until a tool trims it, and what was read of the file."""

    edit: object  # snipux.player.edit.Edit
    footage: Footage


class _Sound:
    """The one thing `CuttingSilence` asks of the editor's player."""

    def __init__(self, has_sound: bool):
        self._has_sound = has_sound

    def has_sound(self) -> bool:
        return self._has_sound


def make_exporter(clip: Clip, format_id: str, destination: Path, binary: str | None):
    """The editor's choice (`Exporting._make_exporter`), for an edit with no
    marks, crop, close-ups or tracks of its own."""
    from snipux.player.export import FfmpegExporter, GifExporter, Mp4Exporter

    edit, footage = clip.edit, clip.footage
    if binary is not None:
        return FfmpegExporter(
            edit.path, destination, edit.trim, format_id, muted=False, binary=binary,
            fps=edit.trim.fps, size=footage.size, has_sound=footage.has_sound,
        )
    if format_id == "gif":
        return GifExporter(edit.path, destination, edit.trim)
    return Mp4Exporter(edit.path, destination, edit.trim, muted=False)


def _system_ffmpeg() -> str | None:
    from snipux.player.export import system_ffmpeg

    return system_ffmpeg()


def wait_until(done: Callable[[], bool], signals: list, seconds: float) -> bool:
    """Run the event loop until `done()`, asked each time one of `signals`
    fires, or until `seconds` have passed. Whether it is done."""
    if done():
        return True
    loop = QEventLoop()
    deadline = QTimer()
    deadline.setSingleShot(True)
    deadline.timeout.connect(loop.quit)

    def check(*_arguments) -> None:
        if done():
            loop.quit()

    for signal in signals:
        signal.connect(check)
    deadline.start(round(seconds * 1000))
    loop.exec()
    deadline.stop()
    for signal in signals:
        signal.disconnect(check)
    return done()


class Cutter:
    """Each step can be swapped, so tests decode, listen to and encode
    nothing."""

    def __init__(
        self,
        read: Callable[[Path], Footage] = read_footage,
        exporter: Callable = make_exporter,
        ffmpeg: Callable[[], str | None] = _system_ffmpeg,
        loudness: type | None = None,
    ):
        self._read = read
        self._make_exporter = exporter
        self._ffmpeg = ffmpeg
        # `CuttingSilence`'s probe: its own, `LoudnessProbe`, unless a test's.
        self._loudness = loudness

    def open(self, path: Path) -> Clip:
        from snipux.annotate.crop import Crop
        from snipux.marks import MarkStore
        from snipux.player.edit import Edit

        footage = self._read(path)
        edit = Edit(path, MarkStore(), Crop(step=2))
        trim = edit.trim
        trim.duration = trim.end = footage.duration
        trim.fps = footage.fps
        return Clip(edit, footage)

    def own_format(self, clip: Clip) -> str:
        """What a cut of the recording is written as: what it was, where that
        can be written, and an MP4 where it cannot."""
        webm = clip.edit.path.suffix.lower() == ".webm"
        return "webm" if webm and self._ffmpeg() is not None else "mp4"

    def cut_silence(self, clip: Clip) -> None:
        """Cut every pause, as the editor's Cut silence does."""
        from snipux.player.silence import CuttingSilence
        from snipux.player.trimsteps import TrimHistory

        if not clip.footage.has_sound:
            raise ToolError(f"{clip.edit.path.name} has no sound, so no silence to cut.")
        edit = clip.edit
        probe = {} if self._loudness is None else {"probe": self._loudness}
        silence = CuttingSilence(
            edit, _Sound(True), TrimHistory(edit.trim, edit.store), **probe
        )
        said, refused = [], []
        silence.said.connect(said.append)
        silence.refused.connect(refused.append)
        silence.run()
        # Its first word is always "Listening…"; the second is its answer.
        finished = wait_until(
            lambda: refused or len(said) > 1, [silence.said, silence.refused],
            LISTENING_SECONDS,
        )
        silence.forget()
        if refused:
            raise ToolError(f"Snipux could not cut silence: {refused[0]}.")
        if not finished:
            raise ToolError("Reading the recording's sound took too long, and was stopped.")

    def write(self, clip: Clip, format_id: str) -> Path | None:
        """Write what is kept as `format_id`, put it on Recent, and say where.
        None when that would only make a copy of the recording."""
        binary = self._ffmpeg()
        self._check(clip, format_id, binary)
        if clip.edit.is_the_recording_already(format_id):
            return None
        exporter = self._make_exporter(clip, format_id, clip.edit.destination(format_id), binary)
        written = _run(exporter)
        remember(written)
        return written

    @staticmethod
    def _check(clip: Clip, format_id: str, binary: str | None) -> None:
        from snipux.player.export import export_availability

        edit = clip.edit
        if format_id == "m4a" and binary is None:
            raise ToolError(_needs_ffmpeg("Writing the sound alone, as M4A,"))
        if format_id == "m4a" and not clip.footage.has_sound:
            raise ToolError(f"{edit.path.name} has no sound to write as M4A.")
        unavailable = export_availability(
            edit.trim.trimmed, ffmpeg=binary is not None,
            webm_needs_encoding=not edit.is_the_recording_already("webm"),
        )
        if format_id in unavailable:
            raise ToolError(_needs_ffmpeg("A WebM that has to be encoded"))
        if edit.trim.cuts and not edit.trim.segments:
            raise ToolError("Everything is cut out, so there is nothing to write.")


def _run(exporter) -> Path:
    """Until `exporter` has written its file or failed."""
    outcome: dict[str, str] = {}
    exporter.finished.connect(lambda written: outcome.setdefault("written", written))
    exporter.failed.connect(lambda why: outcome.setdefault("failed", why))
    exporter.start()
    wait_until(lambda: bool(outcome), [exporter.finished, exporter.failed], EXPORT_SECONDS)
    if "written" in outcome:
        return Path(outcome["written"])
    if "failed" in outcome:
        raise ToolError(f"The recording could not be written: {outcome['failed']}")
    exporter.cancel()
    raise ToolError(
        f"Writing the recording took over {EXPORT_SECONDS // 60} minutes, and was stopped."
    )
