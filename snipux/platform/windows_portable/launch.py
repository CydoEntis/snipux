"""An ordinary run of the downloaded single file: install, then run from
what was installed."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from snipux import log

from .build import bundled_folder_exe, is_current, is_this_process, owned_by_installer
from .install import InstallError, StillRunning, install_folder_build
from .process import run_command, start_app


def hand_off(
    target: Path,
    arguments: list[str],
    *,
    before_start: Callable[[], None] = lambda: None,
) -> int | None:
    """Run this launch from the folder build at `target`, installing it
    first if it is missing or another version. The exit code to finish
    with, or None when this process should carry on itself.

    `before_start` runs once the install is settled and before `target` is
    started for real -- see `WindowsPlatform.hand_off_to_stable_install`.
    """
    folder_exe = bundled_folder_exe()
    if folder_exe is None:
        return None
    # Removal deletes the folder build, which it cannot do from inside it.
    if "--remove" in arguments:
        return None
    if owned_by_installer(target) or is_this_process(target):
        return None
    if not is_current(target, folder_exe) and not _installed(target, folder_exe):
        return None
    before_start()
    return _start(target, arguments)


def _installed(target: Path, folder_exe: Path) -> bool:
    try:
        install_folder_build(target, folder_exe)
    except StillRunning as exc:
        advice = "Quit Snipux from its tray icon and run this file again."
        log.note(f"Note: {exc} {advice}", to_stderr=True)
        return False
    except InstallError as exc:
        advice = "Snipux will keep unpacking itself on each start instead."
        log.note(f"Note: {exc} {advice}", to_stderr=True)
        return False
    return True


def _start(target: Path, arguments: list[str]) -> int | None:
    """Start the folder build with this launch's arguments. None when it
    could not be started at all.

    A launch with arguments is a command someone may be waiting on, so its
    exit code is this one's. A launch without is the tray app, which runs
    until Quit: it is started on its own and this process ends, so the
    downloaded file and the folder it unpacked into are not held open for
    as long as Snipux runs.
    """
    if arguments:
        return run_command(target, arguments)
    return 0 if start_app(target) is not None else None
