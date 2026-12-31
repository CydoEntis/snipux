"""The recording that is open, and everything that has been done to it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from .. import setup_desktop
from ..annotate.crop import Crop
from ..design import tokens
from ..marks import MarkStore
from .export.formats import SUFFIXES
from .tracks import SoundTracks
from .trim import TrimState


class Edit(QObject):
    """Every readout in the window is a phrasing of this one."""

    # It is no longer what was saved, or it has been saved now.
    changed = Signal()

    def __init__(
        self,
        path: Path | None,
        store: MarkStore,
        crop: Crop,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self.path = path
        self.trim = TrimState()
        self.store = store
        self.crop = crop
        self.muted = False
        # The microphone and the computer's sound, when the recording
        # holds them apart and there is an ffmpeg to mix them with.
        self.tracks = SoundTracks(0, 0.0)
        self.saved = True
        # The file the last export wrote, while it still is the clip on
        # screen: Copy and the footer mean that file, not the recording it
        # was cut from. Forgotten the moment the trim or sound changes.
        self.last_export: Path | None = None

    def open(self, path: Path) -> None:
        """Another recording, with no trim and its sound on."""
        self.path = path
        self.trim.duration = self.trim.start = self.trim.end = 0.0
        self.trim.position = 0.0
        self.trim.cuts = []
        self.trim.stretches = []
        self.muted = False
        self.tracks = SoundTracks(0, 0.0)

    def start_over(self) -> None:
        """Nothing has been done to it yet."""
        self.trim.fps = float(tokens.PLAYER_FPS)
        self.saved = True
        self.last_export = None

    def touch(self) -> None:
        self.saved = False
        self.last_export = None
        self.changed.emit()

    def mark_saved(self, written: Path | None = None) -> None:
        self.saved = True
        if written is not None:
            self.last_export = written
        self.changed.emit()

    # -- what there is of it ---------------------------------------------

    @property
    def is_drawn_on(self) -> bool:
        """Marked or cropped: its picture is not the recording's."""
        return bool(self.store or self.crop.kept)

    def now(self) -> tuple:
        """What an export of this recording would be, now."""
        return (
            self.trim.start, self.trim.end, tuple(self.trim.cuts),
            tuple(self.trim.stretches), self.muted, self.tracks.now(), self.store.marks,
            self.crop.kept,
        )

    @property
    def shown_path(self) -> Path | None:
        """The file that is what is on screen."""
        return self.last_export or self.path

    def is_the_recording_already(self, format_id: str) -> bool:
        """Whether exporting `format_id` now would only reproduce the file
        that is open: same container, nothing cut, sound left alone."""
        return (
            format_id in ("mp4", "webm")
            and self.path.suffix.lower() == f".{format_id}"
            and not self.trim.trimmed
            and not self.muted
            and not self.tracks.edited
            and not self.store
            and self.crop.kept is None
        )

    def destination(self, format_id: str, label: str = "") -> Path:
        """Where `format_id` goes; `label` says which part of the sound it
        is, for one track written alone."""
        suffix = SUFFIXES.get(format_id, ".mp4")
        stem = self._export_stem(format_id)
        if label:
            stem = f"{stem} ({label})"
        folder = setup_desktop.load_export_folder() or self.path.parent
        candidate = folder / (stem + suffix)
        index = 2
        # Never the recording itself. An untrimmed MP4 export of an MP4
        # recording used to be handed its own path back, and ffmpeg refuses
        # to write the file it is reading ("Error opening output files").
        while candidate.exists() or candidate == self.path:
            candidate = folder / f"{stem} {index}{suffix}"
            index += 1
        return candidate

    def _export_stem(self, format_id: str) -> str:
        # A trimmed export is a different clip from the recording, so it
        # gets a different name -- PRESERVE_ORIGINAL means never writing
        # over what was recorded. A still is exempt: one frame is not
        # "trimmed", and a PNG called "(trimmed)" describes something
        # the file is not.
        stem = self.path.stem
        if format_id == "frame":
            return stem
        ending = setup_desktop.load_export_ending()
        if ending:
            return f"{stem}{ending}" if ending[0] in " -_(." else f"{stem} {ending}"
        if self.is_drawn_on:
            return f"{stem} (edited)"
        return f"{stem} (trimmed)" if self.trim.trimmed else stem
