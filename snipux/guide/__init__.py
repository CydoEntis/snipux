"""A how-to guide: a picture of each step, and what to do at it.

`steps` is what one is and `document` writes it out; neither knows a widget.
`window` is where its words are written. Nothing of it is on disk until it is
saved.
"""

from .steps import Guide, Step
from .window import GuideWindow

__all__ = ["Guide", "GuideWindow", "Step"]
