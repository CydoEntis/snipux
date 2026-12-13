"""The desktop entry that lets KWin 6.0 to 6.7 hand Snipux a screenshot.

KWin's `org.kde.KWin.ScreenShot2` answers a caller only when a desktop entry
lists the interface under `X-KDE-DBUS-Restricted-Interfaces`, and it finds
that entry from the caller's process: the target of `/proc/<pid>/exe` must
be the first word of the entry's `Exec=`, symlinks resolved. That is never
the launcher the app menu runs. From pip it is the Python interpreter; from
the AppImage it is a binary inside a mount whose path changes at every
launch; only the .deb's `/opt/snipux/snipux` is the same file the menu
starts. So this entry names whatever is running now, and is rewritten when
KWin refuses (`grant`), which covers the AppImage's new path each time.

Hidden from menus with `NoDisplay=true`, which KWin still reads; never
`Hidden=true`, which KDE treats as deleted. KWin reads the first entry it
finds for an executable, so another program's entry for the same Python can
still stand in the way -- docs/design/kde.md. KWin 6.8 checks nothing and
needs none of this.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .. import xdg
from ..entries import remove_entry, write_entry
from ..launcher import exec_argument
from . import sycoca

ENTRY = "snipux-kwin-screenshot.desktop"
INTERFACE = "org.kde.KWin.ScreenShot2"


def running_executable(proc_exe: str = "/proc/self/exe") -> Path:
    """The file this process is, as KWin will see it."""
    try:
        return Path(os.path.realpath(proc_exe, strict=True))
    except OSError:
        return Path(sys.executable).resolve()


def render(executable: Path, frozen: bool) -> str:
    """The entry for `executable`. An interpreter is told to run Snipux."""
    command = exec_argument(executable) + ("" if frozen else " -m snipux") + " --settings"
    return "\n".join([
        "[Desktop Entry]",
        "Type=Application",
        "Name=Snipux",
        "Comment=Lets KWin give Snipux its screenshots",
        f"Exec={command}",
        "Icon=snipux",
        "Terminal=false",
        "NoDisplay=true",
        f"X-KDE-DBUS-Restricted-Interfaces={INTERFACE}",
        "",
    ])


def write(applications_dir: Path | None = None, executable: Path | None = None) -> bool:
    """Write the entry for this process; True when that changed it, which
    is when KWin is worth asking again."""
    directory = applications_dir or xdg.applications_dir()
    executable = executable or running_executable()
    contents = render(executable, getattr(sys, "frozen", False))
    try:
        if (directory / ENTRY).read_text(encoding="utf-8") == contents:
            return False
    except OSError:
        pass
    if not write_entry(directory, contents, executable, "screenshot permission", ENTRY):
        return False
    sycoca.rebuild()
    return True


def grant() -> bool:
    """What the KWin capture backend calls when it is refused."""
    return write()


def remove(applications_dir: Path | None = None) -> None:
    remove_entry(applications_dir or xdg.applications_dir(), "screenshot permission", ENTRY)
