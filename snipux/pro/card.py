"""The card a locked feature shows: what it is part of, and the two ways
on. Views only: `gate` decides when it shows and what Enter key opens."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import AccentButton, SecondaryButton, WinWindow, ui_font
from . import licence, shop
from .features import name_of
from .licence import Standing

_SIZE = (440, 210)


class LockedCard(WinWindow):
    def __init__(
        self,
        feature: str,
        enter_key: Callable[[], None] | None,
        parent: QWidget | None = None,
    ):
        super().__init__(tr("Snipux Pro"), size=_SIZE, parent=parent)
        self.setWindowFlag(Qt.WindowType.Dialog)
        self.maximise_button.hide()
        self.minimise_button.hide()
        self._enter_key = enter_key
        self.heading = _label(
            tr("{feature} is part of Snipux Pro", feature=name_of(feature)), 15, 600,
            tokens.Win.TEXT_PRIMARY,
        )
        self.detail = _label(_detail(licence.load()), 12.5, 400, tokens.Win.TEXT_MUTED)
        column = QVBoxLayout(self.body)
        column.setContentsMargins(22, 18, 22, 18)
        column.setSpacing(10)
        column.addWidget(self.heading)
        column.addWidget(self.detail)
        column.addStretch()
        self._build_buttons()
        self.setFixedSize(*_SIZE)

    def _build_buttons(self) -> None:
        self.key_button = SecondaryButton(tr("Enter key"))
        self.key_button.clicked.connect(self._enter)
        self.key_button.setVisible(self._enter_key is not None)
        self.buy_button = AccentButton(tr("Buy Pro"))
        self.buy_button.clicked.connect(self._buy)
        self.buy_button.setDefault(True)
        self.footer_right.addWidget(self.key_button)
        self.footer_right.addWidget(self.buy_button)

    def _buy(self) -> None:
        QDesktopServices.openUrl(QUrl(shop.STORE_URL))
        self.close()

    def _enter(self) -> None:
        self.close()
        if self._enter_key is not None:
            self._enter_key()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)

    def _handle_edge_event(self, event) -> bool:
        """There is nothing to resize."""
        return False


def _detail(held: licence.Licence) -> str:
    standing = held.standing()
    if standing is Standing.OFFLINE:
        return tr(
            "Snipux has not been able to check your key for 60 days. Connect to "
            "the internet and it will check again."
        )
    if standing is Standing.REFUSED:
        return held.refused
    return tr("Buy Snipux Pro to use it, or enter the key you bought.")


def _label(text: str, size: float, weight: int, colour: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setFont(ui_font(size, weight))
    label.setStyleSheet(f"color: {colour};")
    return label
