"""The portable build's permanent home (SNX-103).

This is what makes the portable `snipux.exe` safe to distribute at all: it is
the route for everyone the installer cannot serve -- Smart App Control blocks
an unsigned installer outright, with no way to click through, which is why
both ship (see docs/releasing.md) -- and until now nothing stopped its Start
Menu/Startup shortcuts from pointing at wherever the user happened to
double-click it from -- typically Downloads, which most people clean out
sooner or later. `ensure_stable_copy()` relocates a running portable build
to `portable_exe_path()` before `install_desktop_integration()` ever points
a shortcut at anything, and `WindowsPlatform.ensure_stable_install()` is the
hook `app._become_resident()` calls on *every* launch that becomes resident
-- not gated behind `run_first_launch_setup()`'s one-time record, since a
newer download run over an older install still has to replace it, and that
record has already been set from the first launch onward.

A portable build is one with PyInstaller's own `sys.frozen` marker -- the
same check `setup_desktop.find_console_script()` already makes first, and for
the same reason: a build like this has no separate console-script wrapper to
point at, it *is* the thing to point at. Everything here is a no-op off one,
which is what keeps this off the one case the ticket says must be untouched:
the check is the first thing `ensure_stable_copy()` does, before it touches
the filesystem at all.

It copies over whatever is already at the target -- most often an older
version's copy -- rather than refusing or renaming around it: combined with
`portable_exe_path()`'s fixed filename, this is what makes running a newer
download replace an older install instead of the two ever coexisting.

That copy is now the fallback. A single-file exe unpacks itself into %TEMP%
on every start wherever it is kept, so `hand_off_to_stable_install()` has the
portable exe install itself in that same folder as a folder build instead,
and finish each launch from it -- `windows_portable.py` has the whole of it.
`ensure_stable_copy()` is what still runs when that cannot be done.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from snipux import log

from .. import windows_portable
from .folders import portable_exe_path


def _already_there(current: Path, target: Path) -> bool:
    """Whether this process is running from `target` -- the ordinary case
    once installed, since every shortcut `install_desktop_integration()`
    writes points there -- or whatever already sits there is the same size
    as this process's own executable: two different builds of a
    PyQt6-bundling, multi-megabyte single-file exe matching in size by
    coincidence is not a real risk worth a slower, full-content comparison
    on every launch, and it is what stops a portable build re-run from its
    original download location (rather than from the shortcut already
    pointed at the copy) from re-copying dozens of megabytes to itself on
    every single launch.
    """
    try:
        return target.exists() and (
            current.samefile(target) or target.stat().st_size == current.stat().st_size
        )
    except OSError:
        return False


def _is_folder_build(current: Path) -> bool:
    """A folder build (what the installer ships) keeps its libraries in
    `_internal` beside the exe. Copied alone, the exe could not start, and
    it would be written over a working install -- so only the
    self-contained single-file build relocates itself."""
    bundle = getattr(sys, "_MEIPASS", None)
    return bundle is not None and Path(bundle).resolve() == current.parent / "_internal"


def ensure_stable_copy() -> Path | None:
    """Copy a portable build to where it will stay, and return that path.

    None when there is nothing to relocate: this is not a portable build at
    all (a `pip`/`pipx` install or a source checkout, both already in a
    stable location a package manager, not this function, is responsible
    for). Never raises. A copy that fails -- a read-only target directory,
    or the target file still locked by an older version of snipux that is
    still running under it -- is a note, not a fatal error, the same "a
    step that can't run is reported, not crashed on" rule every other step
    in this package follows; the caller falls back to wherever this
    process was actually launched from, exactly as if this function did
    not exist.
    """
    if not getattr(sys, "frozen", False):
        return None

    current = Path(sys.executable).resolve()
    target = portable_exe_path()

    if _already_there(current, target):
        return target
    if _is_folder_build(current):
        return None

    # The installer's install is not this file's to write over: one exe
    # swapped for a single-file build leaves an install the uninstaller
    # and the updater both still take for theirs. Answering with it keeps
    # the shortcuts on the installed copy.
    if target.exists() and windows_portable.owned_by_installer(target):
        return target

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(current, target)
    except OSError as exc:
        log.note(f"Note: could not copy snipux to {target}: {exc}", to_stderr=True)
        return None

    print(f"snipux copied to {target}")
    return target


def remove_stable_copy(exe_path: Path) -> bool:
    """The counterpart to `ensure_stable_copy()` (SNX-103): removes the
    portable build's relocated copy, the exact "report plainly, don't
    fail on an already-gone file" shape `remove_icon()` above already
    uses. Windows refuses to delete the exe of a running process
    (`snipux --remove` run from the relocated copy itself, or with the
    tray app still up; checked, WinError 5), and that refusal is a note
    here, not raised, the same as every other removal step in this package.

    The installer's install is left for its uninstaller, which calls
    `--remove` itself and then deletes the folder.
    """
    if windows_portable.owned_by_installer(exe_path):
        print(f"{exe_path} belongs to the Snipux installer -- uninstall Snipux to remove it")
        return True
    if not exe_path.exists():
        print(f"{exe_path} not found -- nothing to remove")
        return True
    try:
        # The exe first: Windows refuses while that build is running, and
        # its libraries are then left alone too, so what remains still starts.
        exe_path.unlink()
        windows_portable.remove_libraries(exe_path)
    except OSError as exc:
        log.note(f"Note: could not remove {exe_path}: {exc}")
        return False
    print(f"Removed {exe_path}")
    return True
