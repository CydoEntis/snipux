"""The overlay's annotate rail.

Still the editor windows' `FloatingBar` underneath. The redesigned rail
replaces this class, keeping the signals and methods the overlay calls.
"""

from snipux.toolbar import FloatingBar


class AnnotateRail(FloatingBar):
    """What the overlay puts beside a selection to mark it up."""


__all__ = ["AnnotateRail"]
