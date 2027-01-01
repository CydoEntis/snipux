"""What one card says and offers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Callable

from PySide6.QtGui import QImage
from PySide6.QtWidgets import QWidget

if TYPE_CHECKING:
    from .card import ResultCard


class Answer(Enum):
    """What became of pressing a button."""

    NONE = "idle"
    BUSY = "busy"
    DONE = "done"
    FAILED = "no"


@dataclass(frozen=True)
class CardAction:
    """One button, known by its `icon`. `run` is handed the card, to change
    it with `show_content`, `answer` or `done`, or to go with `leave_for`.
    `icon_only` shows the label as a tooltip. `done` is the word it has once
    it did what it says."""

    icon: str
    label: str
    run: Callable[[ResultCard], None]
    icon_only: bool = False
    done: str = ""
    answer: Answer = Answer.NONE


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
    # It is about something that did not work.
    failed: bool = False
    # It is about something to do, so nothing is ticked off.
    news: bool = False
    # What a screen reader is told; the title where empty.
    spoken: str = ""
    # How long it stays; 0 is as long as any.
    stays_ms: int = 0
