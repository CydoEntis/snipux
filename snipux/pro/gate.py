"""Where a locked feature is refused: `allow` says whether to go on, and
shows the card when not."""

from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QWidget

from . import is_unlocked

_enter_key: Callable[[], None] | None = None
# The card showing, held: a parentless window is otherwise collected.
_card = None


def set_key_entry(opener: Callable[[], None] | None) -> None:
    """What Enter key on the card does: the resident opens Settings → Pro."""
    global _enter_key
    _enter_key = opener


def allow(feature: str, parent: QWidget | None = None) -> bool:
    """True to go on. False when `feature` is locked, having said so."""
    if is_unlocked(feature):
        return True
    show_card(feature, parent)
    return False


def show_card(feature: str, parent: QWidget | None = None):
    global _card
    from ..webui import dress
    from .card import LockedCard

    if showing() is not None:
        _card.close()
    window = parent.window() if parent is not None else None
    _card = LockedCard(feature, _enter_key, window)
    dress(_card, "locked", window_has_the_keys=True)
    _card.show()
    _card.raise_()
    _card.activateWindow()
    return _card


def showing():
    """The card on screen, or None."""
    try:
        return _card if _card is not None and _card.isVisible() else None
    except RuntimeError:
        # Its window closed, and took it along.
        return None
