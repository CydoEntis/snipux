"""The page's three requests -- activate, check, deactivate -- each off the UI
thread, and what each answer changes."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ....i18n import tr
from ....pro import account, computer_name, lemonsqueezy, licence
from ....pro.checking import LicenceCall


class LicenceRequests(QObject):
    """One at a time. `answered` is a sentence for the page, and whether it
    is good news."""

    busyChanged = Signal(bool)
    answered = Signal(str, bool)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._call: LicenceCall | None = None

    @property
    def busy(self) -> bool:
        return self._call is not None

    def activate(self, key: str) -> None:
        key, computer = key.strip(), computer_name()
        if not key:
            self.answered.emit(tr("Enter the key from your receipt first."), False)
            return
        self._start(
            lambda: lemonsqueezy.activate(key, computer),
            lambda answer: self._activated(key, computer, answer),
        )

    def check(self) -> None:
        held = licence.load()
        self._start(
            lambda: lemonsqueezy.validate(held.key, held.instance_id), self._checked
        )

    def deactivate(self) -> None:
        held = licence.load()
        self._start(
            lambda: lemonsqueezy.deactivate(held.key, held.instance_id), self._deactivated
        )

    def _start(self, ask, then) -> None:
        if self._call is not None:
            return
        self._call = LicenceCall(ask)
        self._call.finished.connect(lambda answer: self._finish(then, answer))
        self.busyChanged.emit(True)
        self._call.start()

    def _finish(self, then, answer: lemonsqueezy.Answer) -> None:
        self._call = None
        self.busyChanged.emit(False)
        then(answer)

    def _activated(self, key: str, computer: str, answer: lemonsqueezy.Answer) -> None:
        if not answer.ok:
            self.answered.emit(answer.problem, False)
        elif account.remember_activation(key, computer, answer):
            self.answered.emit(tr("Snipux Pro is active on this computer. Thank you!"), True)
        else:
            self.answered.emit(tr("Activated, but Snipux could not save the key."), False)

    def _checked(self, answer: lemonsqueezy.Answer) -> None:
        account.remember_check(answer)
        self.answered.emit(tr("Your key is good.") if answer.ok else answer.problem, answer.ok)

    def _deactivated(self, answer: lemonsqueezy.Answer) -> None:
        if account.remember_deactivation(answer):
            self.answered.emit(
                tr("This computer is deactivated. Its place on your key is free."), True
            )
        else:
            self.answered.emit(answer.problem, False)
