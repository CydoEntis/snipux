"""The three ways of showing the recents."""

from __future__ import annotations

from .grid import Grid
from .line import Line
from .rail import Rail
from .stack import Stack

VIEWS: dict[str, type[Rail]] = {"clothesline": Line, "stack": Stack, "grid": Grid}


def other_view(view: str, opened_as: str) -> str:
    """What G goes to: the grid, and from the grid back to the one it was
    opened as, or the clothesline where that was the grid."""
    if view != "grid":
        return "grid"
    return "clothesline" if opened_as == "grid" else opened_as
