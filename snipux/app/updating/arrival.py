"""What is said once as a version comes up: that it updated itself, or that
a pip install needs replacing."""

from __future__ import annotations

from PySide6.QtCore import QTimer

from snipux import __version__, platform, setup_desktop, updates
from snipux.app.updating import stages
from snipux.app.updating.status import UpdateStatus
from snipux.platform import package

# What installed the update runs from the download, and ends once this
# version has come up. It must be gone before the file can be deleted.
_UPDATER_GONE_MS = 10_000


def confirm(status: UpdateStatus) -> None:
    updated = _just_updated()
    if package.is_pip_install():
        _say_pip_is_retired(status)
        return
    if not updated:
        return
    status.show(stages.updated())
    status.open()
    QTimer.singleShot(_UPDATER_GONE_MS, updates.remove_old_downloads)


def _say_pip_is_retired(status: UpdateStatus) -> None:
    if setup_desktop.load_pip_notice_shown():
        return
    setup_desktop.save_pip_notice_shown(True)
    status.show(stages.pip_retired())
    status.open()


def _just_updated() -> bool:
    updating_to = setup_desktop.load_updating_to()
    if updating_to:
        # Once, whichever version came up: after an update that did not
        # work, it is the old one.
        setup_desktop.save_updating_to("")
    # Asked either way: it is also what drops the copy kept in case.
    return platform.current.confirm_update() or updating_to == __version__
