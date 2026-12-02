"""The frozen screen, for a tool that is not a snip: copying text, measuring.

One grab, shown still over every monitor, and the tool's own windows over it.
None of the overlay's chrome is here, and nothing of a snip."""

from .desk import FrozenDesk
from .window import FrozenWindow

__all__ = ["FrozenDesk", "FrozenWindow"]
