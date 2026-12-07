"""One thing in the stack."""

from __future__ import annotations

from PySide6.QtCore import QSizeF
from PySide6.QtWidgets import QWidget

from .card import Card
from .entries import Entry
from .metrics import CARD_PAD, STACK_PICTURE_MAX_H


class StackCard(Card):
    """A card as wide as the stack is, and as tall as its picture is then."""

    def __init__(self, entry: Entry, width: int, parent: QWidget):
        super().__init__(entry, QSizeF(width - 2 * CARD_PAD, STACK_PICTURE_MAX_H), parent)
        self.resize(width, self._card_size().height())
        self._add_buttons()
