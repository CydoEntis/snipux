"""The editor's launcher entry, and the two it replaced."""

from __future__ import annotations

from pathlib import Path

from .. import log
from ..design import PACKAGE_DIR
from . import xdg
from .entries import remove_entry, render_desktop_entry, write_entry
from .icons import install_icons
from .launcher import find_console_script

# The editor's own launcher entry, by filename -- which is also its desktop
# ID, so the .deb's system-wide copy is overridden by this per-user one
# rather than listed twice. Its `MimeType=` line puts Snipux under "Open
# With" for images and recordings. Nothing here writes mimeapps.list, so
# Snipux does not set itself as the default -- though where a type has no
# default at all, XDG may still pick the first entry that claims it (see
# docs/PLATFORM-CAPABILITIES.md).
EDITOR_ENTRY = "snipux-editor.desktop"

# The two entries it replaced. Somebody may have made one the default for a
# type or pinned it to a dock, and deleting the file would break that, so an
# install that has them keeps them -- out of the app grid, and out of "Open
# With". One that does not is never given them.
RETIRED_EDITOR_ENTRIES = {
    "snipux-image-editor.desktop": "image editor",
    "snipux-video-editor.desktop": "video editor",
}


def write_editor_entries(applications_dir: Path, exec_path: Path) -> None:
    entries = {EDITOR_ENTRY: "editor", **_retired_entries_in(applications_dir)}
    for filename, label in entries.items():
        write_entry(
            applications_dir,
            render_desktop_entry(exec_path, PACKAGE_DIR / filename),
            exec_path,
            label,
            filename,
        )


def remove_editor_entries(applications_dir: Path) -> None:
    remove_entry(applications_dir, "editor", EDITOR_ENTRY)
    for filename, label in _retired_entries_in(applications_dir).items():
        remove_entry(applications_dir, label, filename)


def _retired_entries_in(applications_dir: Path) -> dict[str, str]:
    return {
        filename: label
        for filename, label in RETIRED_EDITOR_ENTRIES.items()
        if (applications_dir / filename).exists()
    }


def install_editor_entries(
    *,
    exec_path: Path | None = None,
    applications_dir: Path | None = None,
    hicolor_dir: Path | None = None,
) -> int:
    """Write only the editor's launcher entry and refresh the app icon --
    what an upgrade from an older snipux is missing -- leaving the app's
    own entry, the autostart entry and the shortcut exactly as the user
    has them.

    The same defaults and the same exit-code rule as `run_setup()`.
    """
    if exec_path is None:
        exec_path = find_console_script()
    if exec_path is None:
        log.note("error: could not locate the installed snipux console script", to_stderr=True)
        return 1
    if applications_dir is None:
        applications_dir = xdg.applications_dir()
    write_editor_entries(applications_dir, exec_path)
    # The theme sits beside applications/ under the same XDG data dir.
    if hicolor_dir is None:
        hicolor_dir = applications_dir.parent / "icons" / "hicolor"
    install_icons(hicolor_dir)
    return 0
