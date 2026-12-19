"""Replacing an installed build with a newer one."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from snipux import log

from .. import windows_portable
from .folders import portable_exe_path


def _installed_by_the_installer() -> bool:
    """Whether this exe was put here by snipux-setup, rather than being
    the portable one.

    The uninstaller sitting beside it is the tell, and it is a better
    one than the install path: both builds live in the same %LOCALAPPDATA% directory
    (the installer puts them there precisely so the portable build does
    not duplicate itself), so the directory says nothing. Only the
    installer writes unins000.exe.
    """
    return (Path(sys.executable).parent / "unins000.exe").is_file()


def update_asset_name(version: str) -> str | None:
    """The installer for `version`, for a build that came from one, and
    the portable exe for the portable build running from its own folder.
    """
    if not getattr(sys, "frozen", False):
        return None            # pip updates it in place: platform/package.py
    if _installed_by_the_installer():
        return f"snipux-setup-{version}.exe"
    if windows_portable.can_update(portable_exe_path()):
        return windows_portable.ASSET_NAME
    return None


def build_kind() -> str | None:
    """`installer` or `portable` for the two Windows builds, None for a
    copy Python runs."""
    if not getattr(sys, "frozen", False):
        return None
    return "installer" if _installed_by_the_installer() else "portable"


def install_update(downloaded: Path) -> bool:
    """Run the downloaded installer without its wizard and let it replace
    this process's own exe.

    `/SILENT` because the user already agreed by clicking Update -- a wizard
    at that point is a second answer to the same question -- and not
    `/VERYSILENT`, which shows nothing at all: this process is gone by then,
    and the installer's own progress is the only sign that anything is
    happening.
    The installer starts the new version itself, silent or not.

    Started detached and then True: the installer has to close this
    process to write over its file, and the caller quits on True so it
    happens in the right order rather than being killed mid-snip.
    """
    try:
        subprocess.Popen(
            [str(downloaded), "/SILENT", "/NORESTART"],
            close_fds=True,
        )
    except OSError as exc:
        log.note(f"Note: could not start the update installer: {exc}")
        return False
    return True
