"""The running version's half of updating itself.

A running exe cannot be replaced on Windows, so the download does it: the
new version's own single file, already checked against the release's
SHA-256, is started with `FINISH_FLAG` and this process quits. `finish.py`
is what that one does.

What is passed here is read by another version of Snipux, so neither the
flag, what may follow it, nor the two files beside the download can change.
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

from snipux import log
from snipux.i18n import tr

from ..base import UpdateError
from .build import is_folder_build, is_this_process, owned_by_installer
from .process import start_detached

# What the release workflow attaches (.github/workflows/release.yml).
ASSET_NAME = "snipux.exe"

FINISH_FLAG = "--finish-update"
# Follows the flag when what is being replaced is the single file itself.
SINGLE_FILE = "single-file"
# The file the downloaded version leaves beside itself once it is running,
# and the one it finds there when nobody is waiting for it any more.
STARTED = "started"
CANCELLED = "cancelled"

# Unpacking under a virus scanner. Only one that fails takes anything like
# this long -- showing the error that stopped it, for one.
_START_TIMEOUT_S = 45.0
_POLL_S = 0.1


def is_portable_install(target: Path) -> bool:
    """Whether this process is the portable build, running from where it
    installed itself -- and so the one an update of `target` replaces."""
    return (
        bool(getattr(sys, "frozen", False))
        and is_this_process(target)
        and not owned_by_installer(target)
    )


def can_update(target: Path) -> bool:
    return is_portable_install(target) and _is_writable(target.parent)


def _is_writable(folder: Path) -> bool:
    """Tried rather than asked: on Windows `os.access` reads the read-only
    attribute, which says nothing about a folder."""
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def manual_hint(target: Path) -> str:
    if _is_writable(target.parent):
        return tr("Quit Snipux, then download snipux.exe from the Releases page and run it.")
    return tr(
        "Snipux cannot write to {folder}, so it cannot update itself: "
        "make that folder writable and pick Check for updates again.",
        folder=target.parent,
    )


def start_update(
    downloaded: Path, *, sleep: Callable[[float], None] = time.sleep
) -> None:
    """Start `downloaded` as the updater. Returns once it is running, or
    raises `UpdateError` when it never got that far."""
    arguments = [FINISH_FLAG]
    if not is_folder_build(Path(sys.executable).resolve()):
        arguments.append(SINGLE_FILE)
    try:
        process = start_detached(downloaded, *arguments)
    except OSError as exc:
        log.note(f"Note: could not start the update {downloaded}: {exc}")
        raise UpdateError(tr(
            "Windows would not start the update ({problem}), so "
            "nothing was changed. Try again, or quit Snipux, then download "
            "snipux.exe from the Releases page and run it.",
            problem=exc.strerror or exc,
        )) from exc
    if not _took_over(process, downloaded.with_name(STARTED), sleep):
        log.note(f"Note: the update {downloaded} was started and did not come up")
        raise UpdateError(tr(
            "The update did not start, so nothing was changed. Try again, or "
            "quit Snipux, then download snipux.exe from the Releases page and "
            "run it."
        ))


def _took_over(process, started: Path, sleep: Callable[[float], None]) -> bool:
    for _ in range(int(_START_TIMEOUT_S / _POLL_S)):
        if started.exists():
            return True
        if process.poll() is not None:
            return started.exists()
        sleep(_POLL_S)
    _cancel(started.with_name(CANCELLED))
    return False


def _cancel(marker: Path) -> None:
    try:
        marker.touch()
    except OSError as exc:
        # It finds this version still running, and gives up then.
        log.note(f"Note: could not call off the update: {exc}")
