"""The system's window for where an export goes, and what is made of what
was picked in it."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from ..i18n import tr
from ..winchrome import open_filter
from .export.base import free_path
from .export.formats import SUFFIXES

# What a clip can be written as. The others are not another shape of it: a
# single picture, or the sound alone.
_CLIPS = ("mp4", "webm", "gif")


def ask_where(parent: QWidget, suggested: Path, formats: list[str]) -> Path | None:
    """`formats` are the ones there are to pick, the wanted one first. The
    path that comes back ends in what one of them is written as."""
    filters = [open_filter(_name(format_id), (SUFFIXES[format_id],)) for format_id in formats]
    chosen, picked = QFileDialog.getSaveFileName(
        parent, tr("Export to"), str(suggested), ";;".join(filters)
    )
    if not chosen:
        return None
    place = filters.index(picked) if picked in filters else 0
    return _ending_right(Path(chosen), [SUFFIXES[f] for f in formats], place)


def _ending_right(path: Path, suffixes: list[str], place: int) -> Path:
    """What was typed says what it is to be, unless another type was picked
    in the list: some systems leave the name as it was then."""
    typed = path.suffix.lower()
    if typed in suffixes and (place == 0 or typed == suffixes[place]):
        return path
    stem = path.with_suffix("") if typed in suffixes else path
    # Not the name that was agreed to, so nothing is replaced by it.
    return free_path(stem.with_name(stem.name + suffixes[place]))


def offered(format_id: str, unavailable: dict[str, str]) -> list[str]:
    if format_id not in _CLIPS:
        return [format_id]
    others = [f for f in _CLIPS if f != format_id and not unavailable.get(f)]
    return [format_id, *others]


def format_of(path: Path, wanted: str) -> str:
    if wanted not in _CLIPS:
        return wanted
    return next((f for f in _CLIPS if SUFFIXES[f] == path.suffix.lower()), wanted)


def _name(format_id: str) -> str:
    return {
        "mp4": tr("MP4 video"), "webm": tr("WebM video"), "gif": tr("GIF picture"),
        "m4a": tr("Sound"), "frame": tr("PNG picture"),
    }[format_id]
