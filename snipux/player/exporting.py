"""Writing the edit to a file, and copying that file."""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFileDialog

from .. import output, setup_desktop
from ..annotate import FooterStatus
from ..annotate.crop import CropMode
from ..design import tokens
from .canvas import VideoCanvas
from .closeups.adding import AddingCloseUps
from .edit import Edit
from .hiding import HidingSensitive
from .export import (
    ApartExport,
    CopyExport,
    FfmpegExporter,
    Job,
    export_availability,
    export_frame,
    system_ffmpeg,
)
from .export.base import Export, free_path
from .pace import Pace
from .playback import Playback
from .saving import ask_where, format_of, offered
from .tracks import Track
from ..i18n import tr

_CHECKING = tr("Wait for the check for sensitive text to finish, or stop it")


class Exporting(QObject):
    """The one export there can be at a time."""

    exported = Signal(str)
    starting = Signal()
    # One has been written, whether or not it is what is on screen.
    written = Signal()
    # Whether one is running.
    busyChanged = Signal(bool)
    # Settings has its folder opened after each.
    folderWanted = Signal()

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
        self.format = _usual_format()
        status.folderChangeWanted.connect(self.choose_folder)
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
        self._pace = Pace()
        # The path picked in the system's window, for the export running,
        # and the folder it was in for the next one to start from.
        self._agreed: Path | None = None
        self._last_folder: Path | None = None

    def follow_settings(self) -> None:
        """What the button writes and where, as Settings has it now."""
        self.format = _usual_format()
        if not self.busy:
            self.written.emit()

    def choose_folder(self) -> None:
        """For this export and the ones after it."""
        chosen = QFileDialog.getExistingDirectory(
            self._canvas.window(), tr("Save exports to"),
            str(self._edit.destination(self.format).parent),
        )
        if chosen:
            setup_desktop.save_export_folder(chosen)
            self.follow_settings()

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

    def export_as(self, format_id: str, *, ask: bool | None = None) -> None:
        """Once, as something other than what the button writes, or with
        `ask` against what Settings says of asking where to."""
        usual, self.format = self.format, format_id
        try:
            self.run(ask=ask)
        finally:
            self.format = usual

    def export_track(self, track: Track) -> None:
        """One of the sounds on its own, as it is in the edit."""
        self._solo = replace(track, muted=False, deleted=False)
        try:
            self.export_as("m4a")
        finally:
            self._solo = None

    def run(self, *, ask: bool | None = None) -> None:
        self.starting.emit()
        if self.busy:
            return
        self._settle()
        refusal = self._refusal()
        if refusal:
            self.forget_copy()
            self._status.report(refusal, ok=False)
            return
        asks = setup_desktop.load_ask_where_to_export() if ask is None else ask
        # Copy wants a file to hand over, not a place for it.
        if asks and not self._copy_when_exported:
            self._write_where_asked()
        elif self._edit.is_the_recording_already(self.format):
            # Nothing to change, so nothing to write: re-encoding would
            # cost time and a generation of quality to produce the clip
            # that is already on disk. True with or without ffmpeg.
            self._edit.mark_saved()
            self._status.report(
                tr("Nothing was changed, so {name} is already finished", name=self._edit.path.name),
                ok=True, file=self._edit.path,
            )
        else:
            self._write_where_usual()

    def _write_where_usual(self) -> None:
        self._agreed = None
        destination = self._suggested()
        if self._make_folder(destination.parent):
            self._write(destination)

    def _write_where_asked(self) -> None:
        suggested = self._suggested()
        folder = self._last_folder or suggested.parent
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            folder = self._edit.path.parent
        chosen = ask_where(
            self._canvas.window(), free_path(folder / suggested.name),
            offered(self.format, self.unavailable()),
        )
        if chosen is None:
            return
        if chosen == self._edit.path:
            why = tr("That is the recording itself. Give the export a name of its own")
            self._status.report(why, ok=False)
            return
        self._agreed, self._last_folder = chosen, chosen.parent
        usual, self.format = self.format, format_of(chosen, self.format)
        try:
            self._write(chosen)
        finally:
            self.format = usual

    def _suggested(self) -> Path:
        label = self._solo.kind if self._solo is not None else ""
        return self._edit.destination(self.format, label)

    def _write(self, destination: Path) -> None:
        if self.format == "frame":
            self._write_frame(destination)
        else:
            self._start(destination)

    def _settle(self) -> None:
        """Whatever is half done to the edit is part of it."""
        self._canvas.labels.commit()
        self._crop_mode.apply()

    def _write_frame(self, destination: Path) -> None:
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

    def _start(self, destination: Path) -> None:
        self._pace = Pace()
        self._say_progress(0)
        self.exporter = self._make_exporter(destination)
        self.exporter.progressed.connect(self._on_progress)
        self.exporter.finished.connect(self.finish)
        self.exporter.failed.connect(self.fail)
        self.busy = True
        self._writing = self.format
        self._exported_edit = self._edit.now()
        self.busyChanged.emit(True)
        self.exporter.start()

    def _make_folder(self, folder: Path) -> bool:
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.forget_copy()
            why = tr("Could not use the folder {folder}: {error}", folder=folder, error=error.strerror)
            self._status.report(why, ok=False)
            return False
        return True

    def _make_exporter(self, destination: Path) -> Export:
        edit = self._edit
        if edit.is_the_recording_already(self.format):
            return CopyExport(edit.path, destination, self)
        common = {
            "marks": list(edit.store.marks), "crop": edit.crop.kept,
            "views": self._close_ups.path(),
        }
        quality = setup_desktop.load_export_quality()
        binary = system_ffmpeg()
        if binary is not None:
            return FfmpegExporter(
                edit.path, destination, edit.trim, self.format,
                muted=edit.muted, binary=binary, fps=edit.trim.fps,
                size=self._canvas.source_size, has_sound=self._playback.has_sound(),
                tracks=self._tracks_to_mix(), quality=quality, parent=self, **common,
            )
        job = Job(
            edit.path, destination, edit.trim, self.format, muted=edit.muted, edit=common,
            quality=quality,
        )
        return ApartExport(job, self)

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
        percent = int(fraction * 100)
        # Told of it for every frame, and each time it is said is work.
        if self.busy and self._pace.is_news(percent):
            self._say_progress(percent, self._pace.left(fraction))

    def _say_progress(self, percent: int, left: str = "") -> None:
        self._status.say(
            tr("Exporting… {percent}%", percent=percent), ok=True, progress=percent,
            can_stop=True, left=left,
        )

    def fail(self, why: str) -> None:
        self._end()
        self.forget_copy()
        self._status.report(why, ok=False)

    def _put_over(self, written: str) -> str:
        """In place of the file it was agreed to replace, which an exporter
        leaves alone. One that is in use stays, and this its own name."""
        agreed = self._agreed
        if agreed is None or Path(written) == agreed or Path(written).suffix != agreed.suffix:
            return written
        try:
            os.replace(written, agreed)
        except OSError:
            return written
        return str(agreed)

    def finish(self, written: str) -> None:
        self._end()
        written = self._put_over(written)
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
        after = setup_desktop.load_after_export()
        if after == "folder":
            self.folderWanted.emit()
        if copy or after == "copy":
            output.copy_file_to_clipboard(path)
            self._status.report(tr("Saved and copied {name}", name=path.name), ok=True)

    def _announce(self, written: str, said: str = "") -> None:
        self.written.emit()
        said = said or tr("Saved to {name}", name=Path(written).name)
        self._status.report(said, ok=True, file=Path(written))
        self.exported.emit(written)

    def _end(self) -> None:
        self.busy = False
        self.exporter = None
        self.busyChanged.emit(False)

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


def _usual_format() -> str:
    wanted = setup_desktop.load_export_format()
    # A WebM is not to be had without ffmpeg.
    can = wanted != "webm" or system_ffmpeg() is not None
    return wanted if can else tokens.EXPORT_DEFAULT
