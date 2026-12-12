"""A plain launch that finds a snipux already running: it asks that one for
its Settings, unless that one is an older version, whose place it takes.

Seen on a real Windows PC: 1.6.1, installed with pip, was still in the tray
after `pip uninstall` had deleted its files. The 1.15.0 installer's own
launch handed over to it and exited, and the broken old one opened nothing.
That launch is also what points the Start menu at the new copy
(`first_launch`), so the shortcut went on running the deleted one.
"""

from __future__ import annotations

import time
from typing import Callable

from PySide6.QtWidgets import QMessageBox

import snipux
from snipux.app.transport import Delivery, Transport
from snipux.i18n import tr
from snipux.updates.versions import is_newer

# How long an older resident has to quit. Long enough to save a recording it
# is in the middle of; a launch from the Start menu is waiting on it.
_QUIT_WAIT_S = 5.0
_POLL_S = 0.1


def _tell(message: str) -> None:
    QMessageBox.warning(None, "Snipux", message)


def hand_over_or_take_over(
    transport: Transport,
    *,
    tell: Callable[[str], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int | None:
    """What to do about the snipux this launch found running. None once this
    launch has its place and is to become the resident; otherwise the exit
    code to finish with. `tell` shows the user a sentence: a message box, when
    not given."""
    if not _is_older(transport.ask_version()):
        transport.send_settings_request()
        return 0
    # One too old to know Q hangs up on it, and will not quit for asking.
    if transport.send_quit_request() is not Delivery.IGNORED and _claimed_in_time(
        transport, sleep, clock
    ):
        return None
    # A launch started at the same moment may have taken the place instead.
    # Only one that says so: the old one may still be busy closing.
    answer = transport.ask_version()
    if isinstance(answer, str) and not _is_older(answer):
        transport.send_settings_request()
        return 0
    (tell or _tell)(tr(
        "An older Snipux is still running and did not close. Quit it from its "
        "icon in the tray, or restart the computer, then start Snipux again."
    ))
    return 1


def _is_older(answer: str | Delivery) -> bool:
    if isinstance(answer, str):
        return is_newer(snipux.__version__, answer)
    # Hung up on the question, as everything from before it does. Gone
    # already is older too: there is nothing left to hand over to.
    return answer in (Delivery.IGNORED, Delivery.UNREACHABLE)


def _claimed_in_time(
    transport: Transport, sleep: Callable[[float], None], clock: Callable[[], float]
) -> bool:
    """Whether the place came free, and is this launch's, before the wait is up.

    Claimed rather than only watched: `try_claim` is what settles two
    launches racing for it, and the one that loses sees it taken."""
    deadline = clock() + _QUIT_WAIT_S
    while True:
        if transport.try_claim():
            return True
        if clock() >= deadline:
            return False
        sleep(_POLL_S)
