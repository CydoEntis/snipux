"""The downloaded version's half of an update: started by the version it
replaces, which then quits.

It waits for that one to be gone, installs itself the way running the
download by hand does, and starts what it installed. The version before
stays in the install folder until the new one has come up, and is put back
if it crashes instead. Whatever goes wrong, the version the user had is
started again and they are told.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Callable

from snipux import __version__, log
from snipux.i18n import tr

from .build import bundled_folder_exe, is_this_process, owned_by_installer
from .install import (
    InstallError,
    StillRunning,
    in_use,
    install_folder_build,
    install_single_file,
    is_confirmed,
    restore,
)
from .process import start_app
from .update import CANCELLED, FINISH_FLAG, SINGLE_FILE, STARTED

_QUIT_TIMEOUT_S = 60.0
_COME_UP_TIMEOUT_S = 60.0
_POLL_S = 0.5
_BY_HAND = tr("Download snipux.exe from the Releases page and run it.")


def is_update(target: Path, arguments: list[str]) -> bool:
    return (
        FINISH_FLAG in arguments
        and bool(getattr(sys, "frozen", False))
        and not is_this_process(target)
    )


def finish_update(
    target: Path,
    arguments: list[str],
    *,
    tell: Callable[[str], None],
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """Replace the version at `target` with this one and start it. `tell`
    shows the user a sentence. The exit code to finish with."""
    _say_started()
    quit_or_cancelled = _until(
        lambda: _is_cancelled() or not in_use(target), _QUIT_TIMEOUT_S, sleep
    )
    if _is_cancelled():
        return 1
    if not quit_or_cancelled:
        return _give_up(
            tr(
                "Snipux was still running, so nothing was changed. Quit Snipux, "
                "open it again and pick Update."
            ),
            tell,
        )
    try:
        _install(target, may_be_single_file=SINGLE_FILE in arguments)
    except InstallError as exc:
        return _go_back(target, str(exc), tell)
    return _start_new(target, tell, sleep)


def _say_started() -> None:
    """What `update.start_update` waits for before its process quits."""
    try:
        Path(sys.executable).with_name(STARTED).touch()
    except OSError as exc:
        log.note(f"Note: could not say the update has started: {exc}")


def _is_cancelled() -> bool:
    """Whether the version that started this one has told the user it did
    not work."""
    return Path(sys.executable).with_name(CANCELLED).exists()


def _until(
    condition: Callable[[], bool], timeout: float, sleep: Callable[[float], None]
) -> bool:
    for _ in range(int(timeout / _POLL_S)):
        if condition():
            return True
        sleep(_POLL_S)
    return condition()


def _install(target: Path, *, may_be_single_file: bool) -> None:
    if owned_by_installer(target):
        raise InstallError(tr("It belongs to the Snipux installer now."))
    folder_exe = bundled_folder_exe()
    if folder_exe is None:
        raise InstallError(tr("The file that was downloaded is not a portable Snipux."))
    try:
        install_folder_build(target, folder_exe, keep_replaced=True)
    except StillRunning:
        raise
    except InstallError as exc:
        # A machine that has only ever run the single file is one where the
        # folder build does not start.
        if not may_be_single_file:
            raise
        log.note(f"Note: {exc} Installing the single file instead.")
        install_single_file(target, Path(sys.executable), keep_replaced=True)


def _start_new(
    target: Path, tell: Callable[[str], None], sleep: Callable[[float], None]
) -> int:
    process = start_app(target)
    if process is not None and _came_up(process, target, sleep):
        return 0
    # A process that has just ended may hold its exe a moment longer.
    _until(lambda: not in_use(target), _QUIT_TIMEOUT_S, sleep)
    try:
        restore(target)
    except InstallError as exc:
        return _give_up(
            tr(
                "It was installed and did not start, and the version before it "
                "could not be put back: {problem} {by_hand}",
                problem=exc, by_hand=_BY_HAND,
            ),
            tell,
        )
    return _go_back(target, tr("It did not start."), tell)


def _came_up(process, target: Path, sleep: Callable[[float], None]) -> bool:
    """False only when it crashed. One that is slow, or that found another
    Snipux running and left, is not a reason to put the old one back."""

    def settled() -> bool:
        return is_confirmed(target) or process.poll() is not None

    _until(settled, _COME_UP_TIMEOUT_S, sleep)
    return is_confirmed(target) or not process.poll()


def _go_back(target: Path, reason: str, tell: Callable[[str], None]) -> int:
    """Start the version that is still at `target`, and say why it is that
    one. One already running again is left to it: starting it twice asks it
    for a snip."""
    if in_use(target) or start_app(target) is not None:
        return _give_up(reason + " " + tr("You still have the version you had."), tell)
    return _give_up(
        reason + " " + tr(
            "The version you had could not be started again. {by_hand}", by_hand=_BY_HAND
        ),
        tell,
    )


def _give_up(reason: str, tell: Callable[[str], None]) -> int:
    message = tr(
        "Snipux {version} could not be installed. {reason}", version=__version__, reason=reason
    )
    log.note(f"Note: {message}")
    tell(message)
    return 1
