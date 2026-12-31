"""How the editor exports, and where its messages show."""

from __future__ import annotations

from pathlib import Path

from . import store

# The default first, in each.
EXPORT_FORMATS = ("mp4", "webm", "gif")
EXPORT_QUALITIES = ("balanced", "best", "small")
AFTER_EXPORT = ("say", "folder", "copy")
TOAST_PLACES = (
    "top_centre", "top_right", "top_left", "bottom_centre", "bottom_right", "bottom_left",
)
_LONGEST_ENDING = 40
_NOT_IN_A_NAME = '<>:"/\\|?*'


def load_export_format(config_dir: Path | None = None) -> str:
    """What the Export button writes."""
    return store.read_choice("export_format", EXPORT_FORMATS, EXPORT_FORMATS[0], config_dir)


def save_export_format(format_id: str, config_dir: Path | None = None) -> bool:
    return store.write("export_format", format_id, config_dir)


def load_export_quality(config_dir: Path | None = None) -> str:
    return store.read_choice("export_quality", EXPORT_QUALITIES, EXPORT_QUALITIES[0], config_dir)


def save_export_quality(quality: str, config_dir: Path | None = None) -> bool:
    return store.write("export_quality", quality, config_dir)


def load_export_folder(config_dir: Path | None = None) -> Path | None:
    """Where every export goes; None for beside the recording it is of."""
    stored = store.read(config_dir).get("export_folder")
    return Path(stored).expanduser() if isinstance(stored, str) and stored.strip() else None


def save_export_folder(folder: str | Path, config_dir: Path | None = None) -> bool:
    return store.write("export_folder", str(folder), config_dir)


def load_export_ending(config_dir: Path | None = None) -> str:
    """What an export's name has after the recording's; "" for the word
    that says what was done to it."""
    stored = store.read(config_dir).get("export_ending")
    if not isinstance(stored, str):
        return ""
    kept = "".join(c for c in stored if c.isprintable() and c not in _NOT_IN_A_NAME)
    # Windows drops a dot or a space a name ends on.
    return kept[:_LONGEST_ENDING].rstrip(". ")


def save_export_ending(ending: str, config_dir: Path | None = None) -> bool:
    return store.write("export_ending", ending, config_dir)


def load_ask_where_to_export(config_dir: Path | None = None) -> bool:
    """Whether the system's window for a name and a folder comes first."""
    return store.read(config_dir).get("ask_where_to_export") is not False


def save_ask_where_to_export(ask: bool, config_dir: Path | None = None) -> bool:
    return store.write("ask_where_to_export", ask, config_dir)


def load_after_export(config_dir: Path | None = None) -> str:
    """Besides saying that it is there: open its folder, or copy it."""
    return store.read_choice("after_export", AFTER_EXPORT, AFTER_EXPORT[0], config_dir)


def save_after_export(what: str, config_dir: Path | None = None) -> bool:
    return store.write("after_export", what, config_dir)


def load_toast_place(config_dir: Path | None = None) -> str:
    """Where in a window of Snipux's its short messages show."""
    return store.read_choice("toast_place", TOAST_PLACES, TOAST_PLACES[0], config_dir)


def save_toast_place(place: str, config_dir: Path | None = None) -> bool:
    return store.write("toast_place", place, config_dir)
