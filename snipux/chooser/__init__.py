"""The pre-snip chooser: the row a snip opens with.

`docs/design/bars/README.md` section 1 is the design; the spec,
`docs/design/bars/reference/Snipux Handoff Preview.dc.html`, settles what it
leaves ambiguous; and `docs/design/bars/divergences.md` overrides both
wherever this build differs.

One 42px row hanging from the top edge of the monitor being worked on:

    [camera  dot]  [glyph Region v]  |  [destination]  [eyeOff  timer]
         kind            mode                               flags

Mode is the only label. Every other control is an icon that shows its state,
and the explanation lives in its tooltip and in the hint pill under the row.
Last region is a mode, at the foot of the mode menu.

Picking a mode does not arm it. The row stays up until the user drags or
clicks a window; the modes with nothing left to aim at capture on the pick.
Once a selection exists the row collapses to a 22px tab on the same edge,
and the tab or Space opens it again with everything as it was.

UI and state only. `OverlayWindow` decides what a mode does, which monitor
the row hangs from, and when a selection exists. What has been chosen, and
what can be, is `choices.Choices`, which draws nothing.
"""

from .chooser import Chooser
from .row import ChooserRow

__all__ = ["Chooser", "ChooserRow"]
