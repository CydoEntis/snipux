"""The foot of the window, at the right: the version, and the update to it."""

from __future__ import annotations

import os

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from .. import __version__
from ..i18n import tr
from ..updates.versions import shown
from . import kit


class VersionBar(QWidget):
    """Whatever page is open. The version opens the Updates page."""

    opened = Signal()
    update_requested = Signal()

    def __init__(self):
        super().__init__()
        self.version_button = kit.LinkButton(version_line())
        self.version_button.setToolTip(tr("What's new"))
        self.version_button.clicked.connect(self.opened)
        self.update_button = kit.Button(tr("Update now"), small=True, primary=True)
        self.update_button.hide()
        self.update_button.clicked.connect(self.update_requested)
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 7, 16, 7)
        row.setSpacing(12)
        row.addStretch(1)
        row.addWidget(self.version_button)
        row.addWidget(self.update_button)

    def show_standing(self, standing) -> None:
        """Offer the update there is, and then say how it is going.
        `standing` is `app.updating.standing.Standing`."""
        if standing.version:
            offered = tr("Update to {version}", version=shown(standing.version))
            self.update_button.setText(standing.button if standing.busy else offered)
        self.update_button.set_busy(standing.busy)
        self.update_button.setVisible(bool(standing.version))


def version_line() -> str:
    """`Snipux 0.8.2`, or `Snipux 1.17.0-nightly.20261213` for a nightly.

    `SNIPUX_DEMO=1` leaves the number out, so marketing screenshots do not
    date themselves.
    """
    if os.environ.get("SNIPUX_DEMO") == "1":
        return "Snipux"
    from importlib.metadata import PackageNotFoundError, version

    try:
        ours = version("snipux")
    except PackageNotFoundError:
        # A bundle carries no package metadata, only its own number.
        ours = __version__
    return f"Snipux {shown(ours)}"
