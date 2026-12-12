"""The popovers and menus that open off the floating bar: the style popover,
the capture-mode popover and the family menus.

Each is a small `BarChrome` surface that the bar's owner places by the control
that opened it -- `StylePopover` by the style dot, `CaptureModePopover` by the
capture chip, a `FamilyMenu` or the `StampMenu` by a notched slot -- and each
reports a pick as a signal and decides nothing itself.

`options` is the panel of the tool in hand's options that the overlay's rail
and the image editor's rail both attach to themselves.

Separate from `toolbar` because a menu's rows, keys and sections change
without the bar changing, and separate from `overlay` because `review`
opens the same style popover and family menus over its own canvas. Nothing in
this package imports `overlay`.
"""

from .capturemode import CaptureModePopover
from .capturerows import _CaptureModeRow, _DelayRow, _MenuSeparator
from .cycles import _CycleButton
from .familymenu import FamilyMenu
from .stampmenu import StampMenu
from .stylekeys import STEP_KEY_CODES
from .stylepopover import StylePopover
from .swatches import _CustomColorButton, _SwatchButton

__all__ = [
    "CaptureModePopover",
    "FamilyMenu",
    "StampMenu",
    "StylePopover",
    "_CaptureModeRow",
    "_CustomColorButton",
    "_CycleButton",
    "_DelayRow",
    "_MenuSeparator",
    "STEP_KEY_CODES",
    "_SwatchButton",
]
