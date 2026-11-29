"""Which build this process is, and what is in the install folder."""

from __future__ import annotations

import filecmp
import sys
from pathlib import Path

# Where packaging/windows/snipux.spec puts the folder build's exe inside
# the single-file bundle, relative to `sys._MEIPASS`.
FOLDER_EXE = "_folder_build/snipux.exe"

LIBRARIES = "_internal"
_UNINSTALLER = "unins000.exe"


def bundled_folder_exe() -> Path | None:
    """The folder build's exe this process carries, or None for every build
    but the single-file one -- which is how the rest of this package tells
    that build from a checkout, a pip install and the folder build itself.
    """
    bundle = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or bundle is None:
        return None
    folder_exe = Path(bundle) / FOLDER_EXE
    return folder_exe if folder_exe.is_file() else None


def is_folder_build(exe: Path) -> bool:
    """A folder build (what the installer ships) keeps its libraries in
    `_internal` beside the exe. Copied alone, the exe could not start, and
    it would be written over a working install -- so only the
    self-contained single-file build relocates itself."""
    bundle = getattr(sys, "_MEIPASS", None)
    return bundle is not None and Path(bundle).resolve() == exe.parent / LIBRARIES


def owned_by_installer(target: Path) -> bool:
    """Whether snipux-setup put the build at `target` there. Only the
    installer writes an uninstaller, and the folder says nothing: both
    builds live in the same one.
    """
    return (target.parent / _UNINSTALLER).is_file()


def is_this_process(target: Path) -> bool:
    """Whether this process runs from `target`. For a single-file exe that
    is the fallback copy `windows.stable_copy` leaves when a folder build
    could not be installed. It cannot replace the file it is running from.
    """
    try:
        return Path(sys.executable).samefile(target)
    except OSError:
        return False


def is_current(target: Path, folder_exe: Path) -> bool:
    """Whether `target` is already this build. The folder exe holds every
    Python module of its build, so two that match byte for byte are the
    same version, and an install only ever puts one beside its own
    libraries.
    """
    try:
        return (target.parent / LIBRARIES).is_dir() and filecmp.cmp(
            target, folder_exe, shallow=False
        )
    except OSError:
        return False
