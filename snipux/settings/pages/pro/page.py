"""The Pro page: the key, this computer, and where to buy one."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ....i18n import tr
from ....pro import is_enforced, licence, shop
from ....pro.checking import changes
from ....pro.licence import Standing
from ... import kit
from ...page import Page
from .requests import LicenceRequests


class ProPage(Page):
    identifier = "pro"
    name = tr("Pro")
    summary = tr("Your Snipux Pro key, and the computers it is used on.")
    icon = "sparkle"
    search = (tr("Licence key"), tr("Activate"), tr("Deactivate"), tr("Buy Pro"))

    @classmethod
    def is_shown(cls) -> bool:
        return is_enforced()

    def build(self) -> None:
        self.requests = LicenceRequests(self)
        self.requests.busyChanged.connect(self._show_busy)
        self.requests.answered.connect(self._show_answer)
        self.status = kit.SettingRow(tr("Snipux Pro"))
        self.message = kit.warning()
        self.message.setContentsMargins(4, 0, 0, 0)
        self.message.hide()
        sent = kit.description(tr(
            "Activating sends Lemon Squeezy your key and this computer's name, and "
            "the key is checked again at most once every 30 days. Nothing else is sent."
        ))
        sent.setContentsMargins(4, 0, 0, 0)
        card = kit.Card(self.status, self._key_row(), self._computer_row())
        self.section(tr("Your key"), card, self.message, sent)
        self.section(tr("Buy"), kit.Card(self._buy_row()))
        changes().changed.connect(self.refresh)
        self.refresh()

    def _key_row(self) -> kit.SettingRow:
        self.key_field = kit.TextField(mono=True, placeholder=tr("Licence key"))
        self.key_field.returnPressed.connect(self._activate)
        self.activate_button = kit.Button(tr("Activate"))
        self.activate_button.clicked.connect(self._activate)
        self.key_row = kit.SettingRow(
            tr("Licence key"), tr("From the receipt Lemon Squeezy sent you."),
            _side_by_side(self.key_field, self.activate_button),
        )
        return self.key_row

    def _computer_row(self) -> kit.SettingRow:
        self.check_button = kit.Button(tr("Check now"))
        self.check_button.clicked.connect(self.requests.check)
        self.deactivate_button = kit.Button(tr("Deactivate"))
        self.deactivate_button.clicked.connect(self.requests.deactivate)
        self.computer_row = kit.SettingRow(
            "", "", _side_by_side(self.check_button, self.deactivate_button)
        )
        return self.computer_row

    def _buy_row(self) -> kit.SettingRow:
        button = kit.Button(tr("Buy Pro"))
        button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(shop.STORE_URL)))
        return kit.SettingRow(
            tr("Snipux Pro"),
            tr("One key works on 3 computers. Opens the store in your browser."), button,
        )

    def refresh(self) -> None:
        held = licence.load()
        standing = held.standing()
        self.status.set_description(_standing_text(held, standing))
        self.key_row.setVisible(standing in (Standing.NONE, Standing.REFUSED))
        self.computer_row.setVisible(held.is_held)
        self.computer_row.label.setText(held.computer or tr("This computer"))
        self.computer_row.set_description(
            tr("Activated with the key ending {tail}.", tail=held.key[-4:])
            if held.is_held else ""
        )

    def _activate(self) -> None:
        self.requests.activate(self.key_field.text())

    def _show_busy(self, busy: bool) -> None:
        for button in (self.activate_button, self.check_button, self.deactivate_button):
            button.setEnabled(not busy)
        if busy:
            self._say(tr("Asking Lemon Squeezy…"), True)

    def _show_answer(self, text: str, good: bool) -> None:
        self._say(text, good)
        if good:
            self.key_field.clear()

    def _say(self, text: str, good: bool) -> None:
        self.message.setProperty("kit", "description" if good else "warning")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.message.setText(text)
        self.message.setVisible(bool(text))


def _standing_text(held: licence.Licence, standing: Standing) -> str:
    if standing is Standing.ACTIVE:
        return tr("Active on this computer.")
    if standing is Standing.OFFLINE:
        return tr(
            "Locked: your key has not been checked for 60 days. Connect to the "
            "internet, then press Check now."
        )
    if standing is Standing.REFUSED:
        return tr("Not active: {reason}", reason=held.refused)
    return tr("Not active. Enter your key to unlock the Pro features.")


def _side_by_side(*widgets: QWidget) -> QWidget:
    holder = QWidget()
    row = QHBoxLayout(holder)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    for widget in widgets:
        row.addWidget(widget)
    return holder
