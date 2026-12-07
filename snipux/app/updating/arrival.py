"""The first time a version that updated itself comes up."""

from __future__ import annotations

from PySide6.QtCore import QTimer

from snipux import __version__, platform, setup_desktop, updates
from snipux.app.updating import stages
from snipux.app.updating.status import UpdateStatus

# What installed the update runs from the download, and ends once this
# version has come up. It must be gone before the file can be deleted.
_UPDATER_GONE_MS = 10_000


def confirm(status: UpdateStatus) -> None:
    if not _just_updated():
        return
    status.show(stages.updated())
    status.open()
    QTimer.singleShot(_UPDATER_GONE_MS, updates.remove_old_downloads)


def _just_updated() -> bool:
    updating_to = setup_desktop.load_updating_to()
    if updating_to:
        # Once, whichever version came up: after an update that did not
        # work, it is the old one.
        setup_desktop.save_updating_to("")
    # Asked either way: it is also what drops the copy kept in case.
    return platform.current.confirm_update() or updating_to == __version__
