"""`snipux --remove`: the exact counterpart to `run_setup()`.

`pipx uninstall snipux` only removes the package, not anything `--setup`
wrote outside it, which otherwise leaves a dead autostart entry, a dead
keyboard shortcut, and a ghost application-list entry behind (SNX-83).
Running `--remove` first is what makes an uninstall actually clean.
"""

from __future__ import annotations

from pathlib import Path

from ..config import remove_own_files
from . import kde, xdg
from .actions import ACTIONS
from .editorentries import remove_editor_entries
from .entries import remove_entry
from .icons import remove_icons
from .shortcut import unbind_linux_shortcut


def run_remove(
    *,
    applications_dir: Path | None = None,
    autostart_dir: Path | None = None,
    hicolor_dir: Path | None = None,
    config_dir: Path | None = None,
    hypr_config_dir: Path | None = None,
) -> int:
    """Delete the desktop entry, the editor's entry, the autostart entry, the
    installed icons, the GNOME or Hyprland shortcuts, and snipux's own settings
    and logs.

    The directories default to the same real XDG locations `run_setup()`
    uses, and are only ever overridden by tests.

    Nothing here depends on where (or whether) `snipux` itself is still
    installed: every step only deletes things that may or may not already be
    there. Always returns 0 -- every step already reports its own failure or
    absence as a note rather than raising, so running `--remove` right before
    an uninstall can't itself fail the uninstall.

    `remove_own_files()` deletes the whole `config.json`, not just the
    shortcut key -- which is also where `load_setup_complete()` records
    that desktop integration has already run (SNX-95). That is what makes
    the next launch run first-launch setup again rather than wrongly
    assuming this install is still set up.
    """
    applications_dir = applications_dir or xdg.applications_dir()

    remove_entry(applications_dir, "desktop")
    remove_editor_entries(applications_dir)
    _remove_kde_entries(applications_dir)
    remove_entry(autostart_dir or xdg.autostart_dir(), "autostart")
    remove_icons(hicolor_dir)
    for action in ACTIONS:
        print(unbind_linux_shortcut(hypr_config_dir=hypr_config_dir, action=action))
    remove_own_files(config_dir)
    return 0


def _remove_kde_entries(applications_dir: Path) -> None:
    """KDE's two, where setup wrote them: elsewhere there is nothing to say."""
    if (applications_dir / kde.screenshot_entry.ENTRY).exists():
        kde.screenshot_entry.remove(applications_dir)
    if (applications_dir / kde.shortcut_entry.ENTRY).exists():
        kde.remove_kde_shortcuts(applications_dir)
