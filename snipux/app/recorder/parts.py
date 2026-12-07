"""Keeping a recording that is still in pieces."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from snipux import log, setup_desktop
from snipux.app.notices import Notices
from snipux.app.recents.saves import RecentSaves
from snipux.app.recorder import takes
from snipux.i18n import ntr, tr
from snipux.i18n.qt import listed
from snipux.recording import RecordingPartsError


@dataclass
class _Piece:
    tag: str            # what is added to the recording's name, or ""
    source: Path
    is_video: bool


@dataclass
class _Kept:
    """Where the pieces ended up, and which would not move."""

    moved: list[Path] = field(default_factory=list)
    videos: list[Path] = field(default_factory=list)
    stuck: list[_Piece] = field(default_factory=list)

    def folders(self) -> str:
        folders = [str(folder) for folder in sorted({
            *(path.parent for path in self.moved),
            *(piece.source.parent for piece in self.stuck),
        })]
        return listed(folders)


class PartsKeeper:
    """Saves each piece of a recording that could not be joined, or whose
    last one could not be ended, into the recordings folder on its own,
    numbered, rather than lose any. The sound recorded beside one is kept
    beside it."""

    def __init__(self, notices: Notices, saves: RecentSaves):
        self._notices = notices
        self._saves = saves

    def keep(self, error: RecordingPartsError) -> None:
        pieces = [piece for piece in _pieces_of(error) if takes.has_content(piece.source)]
        kept = _move(pieces)
        self._saves.add(*kept.videos)
        self._notices.say(_what_was_kept(error, len(pieces), kept))


def _pieces_of(error: RecordingPartsError) -> list[_Piece]:
    videos = [
        _Piece(f"(part {index})" if len(error.parts) > 1 else "", Path(part), True)
        for index, part in enumerate(error.parts, 1)
    ]
    sounds = [
        _Piece(f"(sound {index})" if len(error.sound) > 1 else "(sound)", Path(part), False)
        for index, part in enumerate(error.sound, 1)
    ]
    return videos + sounds


def _move(pieces: list[_Piece]) -> _Kept:
    kept = _Kept(stuck=pieces)
    for folder in (setup_desktop.load_recording_folder, takes.recovered_folder):
        if not kept.stuck:
            break
        try:
            # One name for the set, so the parts sort together.
            named = takes.unused_recording_path(folder(), "webm")
        except (OSError, ValueError) as exc:
            log.note(f"Note: the recording's parts could not be kept there: {exc}")
            continue
        pending, kept.stuck = kept.stuck, []
        for piece in pending:
            _move_one(piece, named, kept)
    return kept


def _move_one(piece: _Piece, named: Path, kept: _Kept) -> None:
    destination = takes.free_path(
        named.parent, f"{named.stem} {piece.tag}".strip(), piece.source.suffix
    )
    try:
        takes.move_whole(piece.source, destination)
    except OSError as exc:
        log.note(f"Note: {piece.source} could not be moved: {exc}")
        kept.stuck.append(piece)
        return
    if piece.is_video:
        kept.videos.append(destination)
    kept.moved.append(destination)


def _what_was_kept(error: RecordingPartsError, total: int, kept: _Kept) -> str:
    if not total:
        return tr("Stopping the recording failed: {error}", error=error)
    if kept.stuck:
        return tr(
            "The recording could not be finished, and not all of it could be "
            "moved. What there is of it is in {folders}.",
            folders=kept.folders(),
        )
    if len(error.parts) == 1:
        return tr(
            "The recording could not be finished ({error}). What was recorded "
            "is at {path}",
            error=error, path=kept.moved[0],
        )
    return ntr(
        "The recording's pieces could not be joined, so its {n} "
        "part was saved separately in {folders}.",
        "The recording's pieces could not be joined, so its {n} "
        "parts were saved separately in {folders}.",
        total, folders=kept.folders(),
    )
