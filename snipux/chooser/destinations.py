"""What can happen after a capture, on each side."""

from __future__ import annotations

from snipux.design import tokens
from snipux.i18n import tr

# (id, label, tooltip) as the dropdown offers them. `save` is a stills value
# too -- Settings can start a snip on it -- but it is annotating with another
# button in front, so it has no choice of its own here.
AFTER_ROWS = [
    ("instant", tr("Finish"), tokens.CHOOSER_AFTER_NOTE["instant"]),
    ("edit", tr("Annotate"), tokens.CHOOSER_AFTER_NOTE["edit"]),
    ("review", tr("Edit"), tokens.CHOOSER_AFTER_NOTE["review"]),
]

_DESTINATIONS = {
    "stills": ("instant", "edit", "save", "review"),
    # There is no annotating a video in place; `open` is the player.
    "record": ("instant", "save", "open", "gif"),
}


def is_destination(kind: str, after: str) -> bool:
    return after in _DESTINATIONS[kind]
