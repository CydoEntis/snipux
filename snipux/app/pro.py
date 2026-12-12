"""Snipux Pro in the resident: checking the key now and then, and what the
locked card's Enter key opens.

Nothing at all while Pro is not enforced: no timer, no request.
"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, QTimer

from snipux import pro
from snipux.app.notices import Notices
from snipux.i18n import tr
from snipux.pro import account, gate, lemonsqueezy, licence
from snipux.pro.checking import LicenceCall
from snipux.pro.licence import Standing

# Not while starting up: the tray comes first, and the network can wait.
_FIRST_LOOK_MS = 60 * 1000
# A resident runs for weeks; it looks again this often whether one is due.
_LOOK_AGAIN_MS = 6 * 60 * 60 * 1000


class ProChecks(QObject):
    def __init__(self, notices: Notices, open_key_entry: Callable[[], None]):
        super().__init__()
        self._notices = notices
        self._call: LicenceCall | None = None
        # What the user was last told, so a locked key is said once.
        self._told: Standing | None = None
        self.timer: QTimer | None = None
        if not pro.is_enforced():
            return
        gate.set_key_entry(open_key_entry)
        self.timer = QTimer(self)
        self.timer.setInterval(_LOOK_AGAIN_MS)
        self.timer.timeout.connect(self.check_if_due)
        self.timer.start()
        QTimer.singleShot(_FIRST_LOOK_MS, self, self.check_if_due)

    def check_if_due(self) -> bool:
        """Whether a check was started."""
        held = licence.load()
        if not pro.is_enforced() or self._call is not None or not held.is_held:
            return False
        if not held.is_due():
            return False
        self._call = LicenceCall(
            lambda: lemonsqueezy.validate(held.key, held.instance_id)
        )
        self._call.finished.connect(self._checked)
        self._call.start()
        return True

    def _checked(self, answer: lemonsqueezy.Answer) -> None:
        self._call = None
        after = account.remember_check(answer)
        standing = after.standing()
        if standing is self._told or standing not in (Standing.OFFLINE, Standing.REFUSED):
            self._told = None if standing is Standing.ACTIVE else self._told
            return
        self._told = standing
        if standing is Standing.OFFLINE:
            self._notices.warn(tr(
                "Snipux Pro is locked until Snipux can check your key. "
                "Connect to the internet and it will check again."
            ))
        else:
            self._notices.warn(tr("Snipux Pro is locked: {reason}", reason=after.refused))
