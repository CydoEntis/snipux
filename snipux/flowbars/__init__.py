"""The capture flow's post-selection bars (docs/design/flow, LOCKED).

The chooser lives in `chooser`; this is what replaces it once a selection
exists. One bar per kind -- the recording bar is here, the stills bar is
`toolbar` -- and they never coexist, so they share chrome rather than each
growing their own.

Three rules from the handoff shape every widget here. Each was arrived at by
building the alternative and rejecting it, so breaking one undoes the design
rather than merely changing it:

1. **Every bar is centred on the selection.** Not edge-anchored. Placement is
   the caller's job (`app` owns the geometry), but the consequence is
   here: a centred bar that changes width moves *both* edges, which is why
2. **nothing collapses.** Every control that will ever be in a bar is built
   once and shown or hidden per state, never added and removed -- a bar that
   relaid itself between states would shift sideways under the cursor.
3. **The primary action sits at the LEFT end**, before a divider, and is the
   only accent-filled control. Picking anything to its right never changes
   it.

These are views, not controllers. A bar reports that a control was clicked
and `AppController` decides what that means, the same split the pill this
replaces already used -- which is what lets the audio menu, the destination menu and
the platform's own opinion about what is possible live in one place instead
of three.
"""

from .countdown import CountdownNumeral
from .drawbar import DrawBar
from .flowmenu import FlowMenu
from .recordingbar import RecordingBar
from .regionframe import RegionFrame
from .reopenguard import MenuReopenGuard
from .scrollingbar import ScrollingBar
from .stepsbar import StepsBar

__all__ = [
    "CountdownNumeral",
    "DrawBar",
    "FlowMenu",
    "MenuReopenGuard",
    "RecordingBar",
    "RegionFrame",
    "ScrollingBar",
    "StepsBar",
]
