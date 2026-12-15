"""The per-user folders Snipux puts things in."""

from __future__ import annotations

import os
from pathlib import Path


def start_menu_dir() -> Path:
    """The per-user Start Menu `Programs` folder -- what a shortcut has to
    be written into for Windows to list it as a Start Menu entry at all.
    `%APPDATA%` (`Roaming`, not `Local`) is where Windows itself puts this,
    same as every other per-user shell folder without a dedicated
    `os.environ` entry of its own.
    """
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def startup_dir() -> Path:
    """The per-user Startup folder: a subfolder of `start_menu_dir()` that
    Windows runs the shortcut of every `.lnk` in at login -- see
    `WindowsPlatform.install_desktop_integration` for why this, and not the
    Run registry key, is what snipux uses for autostart.
    """
    return start_menu_dir() / "Startup"


def roaming_app_data_dir() -> Path:
    """`%APPDATA%`, where an app keeps the settings that follow a person
    from one computer to the next, or its fallback when unset."""
    return Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))


def local_app_data_dir() -> Path:
    """`%LOCALAPPDATA%`, or its fallback when unset -- the one place this
    package reads that environment variable, shared by `icon_path()` and
    `portable_exe_path()` (SNX-103) rather than each guessing it
    separately.
    """
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))


def icon_path() -> Path:
    """Where the `.ico` built from the vendored PNGs
    (`setup_desktop.render_ico`) is written -- `%LOCALAPPDATA%\\snipux`,
    the Windows analogue of the `hicolor` icon theme's
    `XDG_DATA_HOME/icons/hicolor` on Linux: a per-user, `Roaming`-excluded
    (this is regenerable, not something a roaming profile needs to carry
    around) cache of something built from files already vendored in the
    package.
    """
    return local_app_data_dir() / "snipux" / "snipux.ico"


def portable_exe_path() -> Path:
    """SNX-103: the stable, per-user home a portable `snipux.exe` copies
    itself to on first run -- the same `%LOCALAPPDATA%\\snipux` directory
    `icon_path()` already writes the generated `.ico` into, not a second
    per-user cache location invented for this.

    Named `snipux.exe` unconditionally, never after whatever the download
    happened to be called (`snipux-1.4.0-portable.exe`, `snipux (1).exe`,
    ...) -- a fixed filename is what makes `ensure_stable_copy()`
    *overwrite* this file on a later run rather than leave two versions
    sitting side by side, which is the whole of what makes "a newer
    version replaces an older install" true: nothing has to notice or
    clean up the old one, because there never is one once the copy lands.

    `SNIPUX_INSTALL_DIR` names another folder for it. That is for trying a
    build's first run without touching the install the machine really has.
    """
    override = os.environ.get("SNIPUX_INSTALL_DIR")
    folder = Path(override) if override else local_app_data_dir() / "snipux"
    return folder / "snipux.exe"
