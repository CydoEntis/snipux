"""How a scrolling screenshot is getting on."""

from __future__ import annotations

from enum import Enum


class Progress(Enum):
    """What one more frame did."""

    STARTED = "started"
    STILL = "still"
    MOVED = "moved"
    UNSURE = "unsure"
    LOST = "lost"
    FULL = "full"
