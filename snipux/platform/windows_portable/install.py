"""Putting a build at `target`, and putting the one before it back.

Either all of it happens or none of it: a failure raises `InstallError`
with what was at `target` still there.
"""

from __future__ import annotations

import errno
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

from snipux.i18n import tr

from .build import FOLDER_EXE, LIBRARIES
from .process import child_environment

STAGING = ".staging"
# The build swapped out. It is deleted at the end of an ordinary install, and
# kept by an update until the new version has come up once.
REPLACED = ".replaced"
_DISCARDED = ".discarded"
_PROBE_TIMEOUT_S = 60


class InstallError(Exception):
    """Nothing was changed. The message is a sentence saying why."""


class StillRunning(InstallError):
    """The build at `target` is running, so it cannot be replaced."""


def install_folder_build(
    target: Path, folder_exe: Path, *, keep_replaced: bool = False
) -> None:
    """Put the single-file build this process is at `target`, as a folder
    build."""

    def assemble(staging: Path) -> None:
        _stage(folder_exe, staging)
        if not _starts(staging / target.name):
            raise InstallError(tr(
                "The copy prepared for {folder} did not start, so it was not put there.",
                folder=target.parent,
            ))

    _install(target, assemble, keep_replaced)


def install_single_file(
    target: Path, exe: Path, *, keep_replaced: bool = False
) -> None:
    """Put a copy of the single-file `exe` at `target`, for a machine that
    does not let a folder build start."""

    def assemble(staging: Path) -> None:
        staging.mkdir()
        shutil.copy2(exe, staging / target.name)

    _install(target, assemble, keep_replaced)


def _install(
    target: Path, assemble: Callable[[Path], None], keep_replaced: bool
) -> None:
    root = target.parent
    staging = root / STAGING
    try:
        root.mkdir(parents=True, exist_ok=True)
        # Left behind only by a run that was killed part-way, or by an update
        # to a version that never came up.
        for leftover in (STAGING, REPLACED, _DISCARDED):
            _discard(root / leftover)
        if in_use(target):
            raise StillRunning(tr(
                "Snipux is running from {path}, so this version could not replace it.",
                path=target,
            ))
        assemble(staging)
        _swap(staging, target)
    except OSError as exc:
        raise InstallError(_reason(exc, root)) from exc
    finally:
        _discard(staging)
    if not keep_replaced:
        _discard(root / REPLACED)


def _reason(exc: OSError, root: Path) -> str:
    if exc.errno == errno.ENOSPC:
        return tr("There is not enough free space in {folder}.", folder=root)
    return tr("Could not install Snipux to {folder}: {problem}.", folder=root, problem=exc)


def in_use(exe: Path) -> bool:
    """Whether `exe` is running: Windows refuses write access to the file
    behind a running process. Asked before copying a hundred megabytes that
    could not then be moved into place.
    """
    try:
        with exe.open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _stage(folder_exe: Path, staging: Path) -> None:
    """Assemble the folder build in `staging`: the unpacked bundle this
    process is running from becomes its libraries, minus the folder exe
    carried inside it, which becomes its exe.
    """
    carried = Path(FOLDER_EXE).parts[0]
    bundle = folder_exe.parent.parent

    def without_the_carried_exe(directory: str, names: list[str]) -> list[str]:
        return [carried] if Path(directory) == bundle and carried in names else []

    shutil.copytree(bundle, staging / LIBRARIES, ignore=without_the_carried_exe)
    shutil.copy2(folder_exe, staging / folder_exe.name)


def _starts(exe: Path) -> bool:
    """Whether `exe` runs to the end of `--help`. A copy that an antivirus
    quarantined a library out of, or that an application-control policy
    refuses to start, fails here instead of at the next login.
    """
    try:
        finished = subprocess.run(
            [str(exe), "--help"],
            env=child_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_PROBE_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return finished.returncode == 0


def _swap(staging: Path, target: Path) -> None:
    """Move the staged build into place, undoing itself if it cannot finish.

    The old exe goes first and the new exe arrives last, so between the
    two there is no `snipux.exe` in the folder at all: a shortcut used at
    that instant finds nothing, never an exe beside another version's
    libraries.
    """
    root = target.parent
    replaced = root / REPLACED
    replaced.mkdir()
    moved: list[str] = []
    libraries_in_place = False
    try:
        for name in (target.name, LIBRARIES):
            if (root / name).exists():
                os.rename(root / name, replaced / name)
                moved.append(name)
        if (staging / LIBRARIES).exists():
            os.rename(staging / LIBRARIES, root / LIBRARIES)
            libraries_in_place = True
        os.replace(staging / target.name, target)
    except OSError:
        if libraries_in_place:
            os.rename(root / LIBRARIES, staging / LIBRARIES)
        for name in reversed(moved):
            os.rename(replaced / name, root / name)
        # rmdir, not rmtree: were anything not put back, it stays findable.
        replaced.rmdir()
        raise


def is_confirmed(target: Path) -> bool:
    """Whether the version an update put at `target` has come up."""
    return not (target.parent / REPLACED).exists()


def confirm(target: Path) -> bool:
    """Drop the way back an update kept, and say whether there was one.

    Moved aside before it is deleted: `restore()` must find all of it or
    none of it.
    """
    root = target.parent
    if is_confirmed(target):
        return False
    _discard(root / _DISCARDED)
    try:
        os.rename(root / REPLACED, root / _DISCARDED)
    except OSError:
        return False   # the next start tries again
    _discard(root / _DISCARDED)
    return True


def restore(target: Path) -> None:
    """Put the version an update replaced back at `target`."""
    root = target.parent
    replaced, staging = root / REPLACED, root / STAGING
    if not (replaced / target.name).is_file():
        raise InstallError(tr("There was no version before it."))
    _discard(staging)
    try:
        os.rename(replaced, staging)
        try:
            _swap(staging, target)
        except OSError:
            os.rename(staging, replaced)
            raise
    except OSError as exc:
        raise InstallError(f"{exc}.") from exc
    _discard(staging)
    confirm(target)


def remove_libraries(target: Path) -> None:
    """Delete what is beside `target`, for `snipux --remove`, once the exe
    itself is gone. Raises OSError like the unlink before it.
    """
    for leftover in (STAGING, REPLACED, _DISCARDED):
        _discard(target.parent / leftover)
    libraries = target.parent / LIBRARIES
    if libraries.is_dir():
        shutil.rmtree(libraries)


def _discard(folder: Path) -> None:
    # Best effort: what cannot be deleted now is deleted by the next install.
    shutil.rmtree(folder, ignore_errors=True)
