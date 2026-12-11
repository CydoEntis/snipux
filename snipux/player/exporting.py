"""Writing the edit to a file, and copying that file."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .. import output
from ..annotate import FooterStatus
from ..annotate.crop import CropMode
from ..design import tokens
from .canvas import VideoCanvas
from .closeups.adding import AddingCloseUps
from .edit import Edit
from .hiding import HidingSensitive
from .export import (
    FfmpegExporter,
    GifExporter,
    Mp4Exporter,
    export_availability,
    export_frame,
    system_ffmpeg,
)
from .export.base import Export
from .playback import Playback
from .tracks import Track
from ..i18n import tr

_CHECKING = tr("Wait for the check for sensitive text to finish, or stop it")


class Exporting(QObject):
    """The one export there can be at a time."""

    exported = Signal(str)
    starting = Signal()
    # One has been written, whether or not it is what is on screen.
    written = Signal()

    def __init__(
        self,
        edit: Edit,
        canvas: VideoCanvas,
        playback: Playback,
        crop_mode: CropMode,
        status: FooterStatus,
        close_ups: AddingCloseUps,
        hiding: HidingSensitive,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._canvas = canvas
        self._playback = playback
        self._crop_mode = crop_mode
        self._status = status
        self._close_ups = close_ups
        self._hiding = hiding
        self.format = tokens.EXPORT_DEFAULT
        self.busy = False
        self.exporter: Export | None = None
        # What the export running writes.
        self._writing = ""
        # The edit the export running is of.
        self._exported_edit: tuple = ()
        # Copy pressed over an unexported edit: the export runs first and
        # its result is what gets copied.
        self._copy_when_exported = False
        # The one sound being written alone, while one is.
        self._solo: Track | None = None

    # -- what can be written ------------------------------------------------

    def unavailable(self) -> dict[str, str]:
        """`export_availability` for the recording that is open."""
        reasons = export_availability(
            self._edit.trim.trimmed,
            webm_needs_encoding=not self._edit.is_the_recording_already("webm"),
        )
        sound = self._why_no_sound_alone()
        return {**reasons, "m4a": sound} if sound else reasons

    def _why_no_sound_alone(self) -> str:
        if system_ffmpeg() is None:
            return tr("Needs ffmpeg")
        if not self._playback.has_sound():
            return tr("This recording has no sound")
        return tr("The sound is muted") if self._edit.muted else ""

    def _refusal(self) -> str:
        if self._hiding.busy:
            # Nothing leaves with the boxes it is about to get still missing.
            return _CHECKING
        reason = self.unavailable().get(self.format, "")
        trim = self._edit.trim
        if not reason and self.format != "frame" and trim.cuts and not trim.segments:
            return tr("Everything is cut out, so there is nothing to export")
        return reason

    # -- one export ----------------------------------------------------------

    def export_as(self, format_id: str) -> None:
        """Once, as something other than what the button writes."""
        usual, self.format = self.format, format_id
        try:
            self.run()
        finally:
            self.format = usual

    def export_track(self, track: Track) -> None:
        """One of the sounds on its own, as it is in the edit."""
        self._solo = replace(track, muted=False, deleted=False)
        try:
            self.export_as("m4a")
        finally:
            self._solo = None

    def run(self) -> None:
        self.starting.emit()
        if self.busy:
            return
        self._settle()
        refusal = self._refusal()
        if refusal:
            self.forget_copy()
            self._status.report(refusal, ok=False)
        elif self.format == "frame":
            self._write_frame()
        elif self._edit.is_the_recording_already(self.format):
            # Nothing to change, so nothing to write: re-encoding would
            # cost time and a generation of quality to produce the clip
            # that is already on disk. True with or without ffmpeg.
            self._edit.mark_saved()
            self._status.report(
                tr("No edits to export — it is already {name}", name=self._edit.path.name),
                ok=True,
            )
        else:
            self._start()

    def _settle(self) -> None:
        """Whatever is half done to the edit is part of it."""
        self._canvas.labels.commit()
        self._crop_mode.apply()

    def _write_frame(self) -> None:
        destination = self._edit.destination(self.format)
        try:
            written = export_frame(self._canvas.marked_frame(), destination)
        except (ValueError, OSError) as error:
            self._status.report(str(error), ok=False)
            return
        # A still is not the clip: exporting one frame does not mean the
        # trim has been written anywhere, so it must not clear the dirty
        # mark.
        self._end()
        self.forget_copy()
        self._announce(written)

    def _start(self) -> None:
        self._say_progress(0)
        label = self._solo.kind if self._solo is not None else ""
        self.exporter = self._make_exporter(self._edit.destination(self.format, label))
        self.exporter.progressed.connect(self._on_progress)
        self.exporter.finished.connect(self.finish)
        self.exporter.failed.connect(self.fail)
        self.busy = True
        self._writing = self.format
        self._exported_edit = self._edit.now()
        self.exporter.start()

    def _make_exporter(self, destination: Path) -> Export:
        edit = self._edit
        common = {
            "marks": list(edit.store.marks), "crop": edit.crop.kept,
            "views": self._close_ups.path(), "parent": self,
        }
        binary = system_ffmpeg()
        tracks = self._tracks_to_mix()
        if tracks:
            common["tracks"] = tracks
        if binary is not None:
            return FfmpegExporter(
                edit.path, destination, edit.trim, self.format,
                muted=edit.muted, binary=binary, fps=edit.trim.fps,
                size=self._canvas.source_size, has_sound=self._playback.has_sound(),
                **common,
            )
        if self.format == "gif":
            return GifExporter(edit.path, destination, edit.trim, **common)
        return Mp4Exporter(
            edit.path, destination, edit.trim, muted=edit.muted, **common
        )

    def _tracks_to_mix(self) -> list[Track] | None:
        """The sounds to rebuild the recording's from: the one written
        alone, or all of them once any has been changed -- until then the
        file's own mix is the sound."""
        if self._solo is not None:
            return [self._solo]
        tracks = self._edit.tracks
        return list(tracks) if tracks.edited else None

    # -- what it reports -----------------------------------------------------

    def _on_progress(self, fraction: float) -> None:
        if self.busy:
            self._say_progress(int(fraction * 100))

    def _say_progress(self, percent: int) -> None:
        self._status.say(tr("Exporting… {percent}%", percent=percent), ok=True)

    def fail(self, why: str) -> None:
        self._end()
        self.forget_copy()
        self._status.report(why, ok=False)

    def finish(self, written: str) -> None:
        self._end()
        copy, self._copy_when_exported = self._copy_when_exported, False
        # Edited since, what is on screen is a trim that exists nowhere but
        # in this window.
        if self._edit.now() != self._exported_edit:
            name = Path(written).name
            self._announce(
                written,
                tr("Saved to {name}. Not copied: the edit has changed since", name=name)
                if copy else tr("Saved to {name}. The edit has changed since", name=name),
            )
            return
        path = Path(written)
        if self._writing == "m4a":
            # The sound alone is not the clip: the edit is no more saved.
            self._announce(written)
            return
        self._edit.mark_saved(path)
        self._announce(written)
        if copy:
            output.copy_file_to_clipboard(path)
            self._status.report(tr("Saved and copied {name}", name=path.name), ok=True)

    def _announce(self, written: str, said: str = "") -> None:
        self.written.emit()
        said = said or tr("Saved to {name}", name=Path(written).name)
        self._status.report(said, ok=True)
        self.exported.emit(written)

    def _end(self) -> None:
        self.busy = False
        self.exporter = None

    def cancel(self) -> None:
        exporter = self.exporter
        self._end()
        self.forget_copy()
        if exporter is not None:
            exporter.cancel()

    # -- copying ---------------------------------------------------------------

    def forget_copy(self) -> None:
        """Whatever Copy was waiting for is not coming."""
        self._copy_when_exported = False

    def copy_file(self) -> None:
        """A file *reference*, not the bytes.

        Pastes into a chat, an upload field or a file manager, and does
        nothing in an image editor -- the same rule the capture flow's Copy
        follows for a recording.
        """
        # `output.copy_file_to_clipboard`, not a QMimeData built here: that
        # helper also sets the `x-special/gnome-copied-files` flavour, which
        # is the only one Nautilus reads for a paste, and percent-encodes
        # the URI. Every default filename contains spaces, so a hand-built
        # copy failed to paste into a GNOME file manager every single time.
        if self.busy or self._hiding.busy:
            waiting = _CHECKING if self._hiding.busy else tr("Wait for the export to finish first")
            self._status.say(waiting, ok=False)
            return
        self._settle()
        if not self._edit.saved and self.format != "frame":
            # An edit that has not been written anywhere. Copying the
            # recording it was made on handed over the untrimmed original
            # with nothing to say so; the clip on screen is what Copy
            # means, so it is written first and that file is copied.
            self._copy_when_exported = True
            self.run()
            return
        target = self._edit.shown_path
        output.copy_file_to_clipboard(target)
        self._status.report(tr("Copied {name}", name=target.name), ok=True)
