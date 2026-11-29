"""The first time a version that updated itself comes up."""

from __future__ import annotations

from typing import Callable

from PyQt6.QtCore import QTimer

from snipux import __version__, platform, updates

# What installed the update runs from the download, and ends once this
# version has come up. It must be gone before the file can be deleted.
_UPDATER_GONE_MS = 10_000


def confirm(say: Callable[[str], None]) -> None:
    if not platform.current.confirm_update():
        return
    say(f"Updated to Snipux {__version__}.")
    QTimer.singleShot(_UPDATER_GONE_MS, updates.remove_old_downloads)
