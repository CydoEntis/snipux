"""The capture flow's post-selection bars (docs/design/flow, LOCKED).

The chooser lives in `chooser`; this is what replaces it once a selection
exists. One bar per kind -- the recording bar is here, the stills bar is
`toolbar` -- and they never coexist, so they share chrome rather than each
growing their own.

Two rules hold for every bar here. Placement is the caller's job (`app`
owns the geometry), and bars are centred on the selection, so one that changes
width moves both its edges. That is why every control a bar will ever have is
built once and shown or hidden per state, never added and removed: a bar that
relaid itself would shift sideways under the cursor.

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
from .replaybar import ReplayBar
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
    "ReplayBar",
    "ScrollingBar",
    "StepsBar",
]
