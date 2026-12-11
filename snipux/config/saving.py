"""Where snips and recordings are written and what their files are called, and
the last few that were."""

from __future__ import annotations

from pathlib import Path

from ..design import tokens
from . import store
from .pins import pinned_paths


def default_save_folder() -> Path:
    return Path.home() / "Pictures" / "snipux"


def load_save_folder(config_dir: Path | None = None) -> Path:
    stored = store.read(config_dir).get("save_folder")
    return Path(stored) if isinstance(stored, str) and stored else default_save_folder()


def save_save_folder(folder: str | Path, config_dir: Path | None = None) -> bool:
    return store.write("save_folder", str(folder), config_dir)


def load_filename_pattern(config_dir: Path | None = None) -> str:
    stored = store.read(config_dir).get("filename_pattern")
    return stored if isinstance(stored, str) and stored else tokens.FILENAME_DEFAULT


def save_filename_pattern(pattern: str, config_dir: Path | None = None) -> bool:
    return store.write("filename_pattern", pattern, config_dir)


def load_screenshot_format(config_dir: Path | None = None) -> str:
    """The extension a screenshot is saved under, without the dot: one of
    `tokens.FORMATS`."""
    known = {extension for extension, _name in tokens.FORMATS}
    return store.read_choice("screenshot_format", known, tokens.FORMATS[0][0], config_dir)


def save_screenshot_format(extension: str, config_dir: Path | None = None) -> bool:
    return store.write("screenshot_format", extension, config_dir)


def load_jpeg_quality(config_dir: Path | None = None) -> int:
    """How hard a JPEG screenshot is compressed, within `tokens.QUALITY_RANGE`."""
    stored = store.read(config_dir).get("jpeg_quality")
    low, high = tokens.QUALITY_RANGE
    if type(stored) is not int or not low <= stored <= high:
        return tokens.QUALITY_DEFAULT
    return stored


def save_jpeg_quality(quality: int, config_dir: Path | None = None) -> bool:
    return store.write("jpeg_quality", int(quality), config_dir)


def default_recording_folder() -> Path:
    """Where recordings go when nothing is stored.

    `~/Videos`, not `default_save_folder()`'s `~/Pictures`: recordings used
    to share the stills folder outright, which put video files in among
    screenshots. Hardcoded the same way `default_save_folder()` is rather
    than routed through `platform.current` -- that seam's own
    `default_save_folder` is not on this path either (nothing calls it),
    and inventing a second, inconsistent convention for the recording
    twin of an existing function would be the surprising choice. macOS
    calls this folder "Movies" and a localized Linux desktop may call it
    something else again; both are wrong here for the same reason
    `default_save_folder()` is already wrong there, and are worth fixing
    together rather than only for the newer of the two.
    """
    return Path.home() / "Videos" / "snipux"


def load_recording_folder(config_dir: Path | None = None) -> Path:
    stored = store.read(config_dir).get("recording_folder")
    return (
        Path(stored)
        if isinstance(stored, str) and stored
        else default_recording_folder()
    )


def save_recording_folder(folder: str | Path, config_dir: Path | None = None) -> bool:
    return store.write("recording_folder", str(folder), config_dir)


def load_recording_filename_pattern(config_dir: Path | None = None) -> str:
    stored = store.read(config_dir).get("recording_filename_pattern")
    return (
        stored
        if isinstance(stored, str) and stored
        else tokens.RECORDING_FILENAME_DEFAULT
    )


def save_recording_filename_pattern(
    pattern: str, config_dir: Path | None = None
) -> bool:
    return store.write("recording_filename_pattern", pattern, config_dir)


# How many saved files are kept on record. The tray menu lists fewer
# (`tokens.TRAY_SAVES`), so that it does not turn into a file manager.
RECENT_CAPTURES_MAX = 100


def _capped(paths: list[Path], config_dir: Path | None) -> list[Path]:
    """The newest `RECENT_CAPTURES_MAX`, not counting pinned ones, which are
    kept whatever their age."""
    pinned = pinned_paths(config_dir)
    kept, room = [], RECENT_CAPTURES_MAX
    for path in paths:
        if path in pinned:
            kept.append(path)
        elif room:
            kept.append(path)
            room -= 1
    return kept


def load_recent_captures(config_dir: Path | None = None) -> list[Path]:
    """The last few files snipux has written, newest first -- what the
    tray's Recent section lists (#85).

    Persisted for the same reason `last_region` above is: autostart means
    the process reached for in the morning is a fresh one, so an
    in-memory-only list would already be empty by the time anyone opened
    the tray.

    Every stored entry is expected to be a path string; anything else -- a
    non-list value, a non-string entry -- is dropped rather than raised,
    the same direction every loader here takes: a hand-edited or truncated
    config must leave the section simply shorter, never break the menu
    that reads it. Whether a path still exists on disk is not this
    function's job -- `AppController` checks that itself each time the
    section is rebuilt, since a file can vanish between one rebuild and
    the next.
    """
    stored = store.read(config_dir).get("recent_captures")
    if not isinstance(stored, list):
        return []
    paths = [Path(entry) for entry in stored if isinstance(entry, str) and entry]
    return _capped(paths, config_dir)


def save_recent_captures(paths: list[Path], config_dir: Path | None = None) -> bool:
    """Replace the whole Recent list with `paths`, newest first, capped --
    what is written back once any entry whose file is gone has been dropped.
    """
    stored = [str(path) for path in _capped(paths, config_dir)]
    return store.write("recent_captures", stored, config_dir)


def add_recent_capture(path: Path, config_dir: Path | None = None) -> bool:
    """Record `path` as the newest capture, for the tray's Recent section.

    Called only for a capture that actually left a file behind -- a
    clipboard-only destination has nothing to reopen later, so its caller
    never reaches this.
    """
    existing = [p for p in load_recent_captures(config_dir) if p != path]
    return save_recent_captures([path] + existing, config_dir)
