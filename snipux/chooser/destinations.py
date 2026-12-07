"""What can happen after a capture, on each side."""

from __future__ import annotations

from snipux.design import tokens
from snipux.i18n import tr


# `AFTER_CAPTURE` carries the ids and Settings' long prose; this binds each id
# to the glyph and short label the chooser draws, and the note its tooltip
# reads. The ids stay the shared spine, so a destination cannot exist on one
# surface and not the other.
AFTER_ROWS = [
    ("instant", "copy", tr("Instant"), tokens.CHOOSER_AFTER_NOTE["instant"]),
    ("edit", "pen", tr("Edit"), tokens.CHOOSER_AFTER_NOTE["edit"]),
    ("save", "save", tr("Save"), tokens.CHOOSER_AFTER_NOTE["save"]),
    ("review", "eye", tr("Review"), tokens.CHOOSER_AFTER_NOTE["review"]),
]

# The record side's own vocabulary: Copy, Save, Open and GIF, never Edit or
# Review, because there is no annotate-in-place for a video. `instant` and
# `save` mean the same on both sides; `open` is the player, not the review
# window.
RECORD_AFTER_ROWS = [
    ("instant", "copy", tr("Copy"), tokens.CHOOSER_RECORD_AFTER_NOTE["instant"]),
    ("save", "save", tr("Save"), tokens.CHOOSER_RECORD_AFTER_NOTE["save"]),
    ("open", "pen", tr("Open"), tokens.CHOOSER_RECORD_AFTER_NOTE["open"]),
    ("gif", "image", "GIF", tokens.CHOOSER_RECORD_AFTER_NOTE["gif"]),
]


def destinations(kind: str) -> list[tuple[str, str, str, str]]:
    """The (id, glyph, label, note) rows `kind` offers, in the order a click
    steps through them."""
    return RECORD_AFTER_ROWS if kind == "record" else AFTER_ROWS


def is_destination(kind: str, after: str) -> bool:
    return after in {value for value, *_rest in destinations(kind)}


def after_display(identifier: str, kind: str = "stills") -> tuple[str, str, str]:
    """(glyph, label, note) for a destination, or for this side's default
    when `identifier` is not one of its destinations."""
    for value, glyph, label, note in destinations(kind):
        if value == identifier:
            return glyph, label, note
    default = tokens.RECORD_AFTER_DEFAULT if kind == "record" else tokens.AFTER_DEFAULT
    return after_display(default, kind)
