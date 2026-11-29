"""The overlay that is open, if one is."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from snipux.overlay import OverlayWindow


@dataclass
class OpenOverlay:
    """Held because a parentless widget is fair game for Python's GC to
    collect out from under the still-open window. The snip flow sets and
    clears it; a recording reads it, and closes the window."""

    window: OverlayWindow | None = None
