"""The cards that say a capture was copied or saved, in a corner of the
monitor it came from, with the next things to do with it.

Views and the stack they are shown in. What the buttons do is the caller's:
`app.snip.announcement` and `app.recorder.finished`.
"""

from .card import ResultCard
from .content import Answer, CardAction, CardContent
from .host import ResultCards

__all__ = ["Answer", "CardAction", "CardContent", "ResultCard", "ResultCards"]
