"""What one card says and offers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from .card import ResultCard


@dataclass(frozen=True)
class CardAction:
    """One button. `run` is handed the card, to change it with
    `show_content` or `done`, or to `close` it. `icon_only` shows the label
    as a tooltip."""

    icon: str
    label: str
    run: Callable[[ResultCard], None]
    icon_only: bool = False


@dataclass
class CardContent:
    title: str
    picture: QImage | None = None
    # The line under the title.
    detail: str = ""
    # A recording's length as text, "" where it is not known; None for a
    # picture.
    duration: str | None = None
    actions: tuple[CardAction, ...] = ()
    # What clicking the thumbnail does.
    on_open: Callable[[], None] | None = None
    # Drags the file out of the thumbnail it is handed, and returns once it
    # has been let go of.
    drag: Callable[[QWidget], object] | None = None
    # What a screen reader is told; the title where empty.
    spoken: str = ""
