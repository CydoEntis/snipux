"""The small card that says a capture was copied or saved, bottom-right of
the monitor it came from, with the next things to do with it.

Views and the one slot they are shown in. What the buttons do is the
caller's: `app.snip.announcement` and `app.recorder.finished`.
"""

from .card import ResultCard
from .content import CardAction, CardContent
from .host import ResultCards

__all__ = ["CardAction", "CardContent", "ResultCard", "ResultCards"]
