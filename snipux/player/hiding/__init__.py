"""Hide sensitive, for a recording: black out passwords, keys and card
numbers for as long as they are on screen.

The screenshot version reads one picture once. A recording is read a frame
at a time, off the UI thread (`scan`), and only the frames that need it
(`sampling`); every value found is followed from frame to frame
(`spans`), and each one becomes a solid `Redact` with a `span` -- an
ordinary mark, which every exporter already draws for part of a clip, and
which the user can move, resize, retime or delete like any other.

`sensitive` finds the values and the platform seam reads the text, exactly
as for a screenshot. Nothing in this package knows which OS it is on.
"""

from .adding import HidingSensitive

__all__ = ["HidingSensitive"]
