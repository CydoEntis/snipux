"""Shared chrome for snipux's two ordinary windows -- Settings and review.

`docs/design/handoff-windows.md` is the authority for everything here. Both
windows are frameless and draw their own title bar, so they need the same
title bar, the same footer, the same switches and buttons; building that
twice is how the two drift apart. The overlay does not use any of it -- it
has no window chrome at all, and its palette is warm glass over a frozen
desktop rather than this opaque neutral dark.

Nothing in this package knows what a setting or a screenshot is. It is the
frame; `settings/` and the editors fill it.
"""

from .buttons import AccentButton, SecondaryButton
from .emptystate import EmptyState, open_filter
from .fonts import _mono_font, _ui_font
from .labels import Badge, SectionHeading
from .scrollbar import SCROLLBAR_W, scrollbar_style
from .switch import Switch
from .titlebar import _TitleBarButton
from .window import WinWindow
from .zoom import ZoomBadge
