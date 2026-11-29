"""The floating annotation bar: its buttons, the tool vocabulary they share,
and the hint strip that hangs under it.

`FloatingBar` is the row of tools and actions that sits by a selection in
the overlay and in the review window while it annotates; `ToolHintStrip`
names the active tool beneath it. Both are views: they report what was
clicked and the window that owns them decides what it means.

Separate from `overlay.py` because the bar is shared annotation chrome, not
part of the frozen-frame overlay -- `review.py` builds the same bar -- and
because it changes for its own reasons (a new tool, a new slot, a restyle)
that have nothing to do with selection or painting the frame. `BarChrome`,
the press-swallowing base every piece of overlay chrome is built on, lives
here too, so the popovers and the smaller chrome can build on it without
importing the overlay. Nothing in this package imports `overlay.py`.

docs/design/bars/README.md, section 2, is the authority for the stills bar,
and docs/design/bars/divergences.md overrides it wherever the two differ.
Every size and colour comes from `tokens.BarMetric`/`BarColor`. Two things
that section calls out because they are easy to get wrong: the bar's fill is
a 94%-alpha *paint*, never a 94%-*opacity* widget -- that would wash every
glyph out along with the background; and the bar's position is clamped so it
can never leave the selection's monitor.
"""

from .bar import FloatingBar
from .buttons import _Divider, _PillButton
from .chrome import BarChrome
from .hintstrip import ToolHintStrip, _ToolPill
from .notch import _Notch
from .tools import _TOOL_SHORTCUT_KEYS, bar_keys, _tool_label

__all__ = [
    "FloatingBar",
    "ToolHintStrip",
    "BarChrome",
    "_Divider",
    "_Notch",
    "_PillButton",
    "_TOOL_SHORTCUT_KEYS",
    "_ToolPill",
    "bar_keys",
    "_tool_label",
]
