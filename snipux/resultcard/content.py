"""What one card says and offers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from PySide6.QtGui import QImage

if TYPE_CHECKING:
    from .card import ResultCard


@dataclass(frozen=True)
class CardAction:
    """One icon button. `run` is handed the card, to retitle it with `done`
    or to `close` it."""

    icon: str
    tip: str
    run: Callable[[ResultCard], None]


@dataclass
class CardContent:
    title: str
    picture: QImage | None = None
    # A recording's length as text, "" where it is not known; None for a
    # picture.
    duration: str | None = None
    actions: tuple[CardAction, ...] = ()
    # What clicking the thumbnail does.
    on_open: Callable[[], None] | None = None
