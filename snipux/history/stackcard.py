"""One thing in the stack."""

from __future__ import annotations

from PySide6.QtCore import QMargins
from PySide6.QtWidgets import QWidget

from .card import Card, Context
from .entries import Entry
from .metrics import STACK_CARD_PAD

_MARGINS = QMargins(STACK_CARD_PAD, STACK_CARD_PAD, STACK_CARD_PAD, STACK_CARD_PAD)


class StackCard(Card):
    """A card as wide as the stack is."""

    def __init__(self, entry: Entry, context: Context, width: int, parent: QWidget):
        super().__init__(entry, context, width - 2 * STACK_CARD_PAD, _MARGINS, parent)
