"""What can happen when a recording stops, as the rail words it."""

from __future__ import annotations

from snipux import design
from snipux.i18n import tr

# The rail's glyph for each of `tokens.RECORD_DESTINATIONS`' ids.
_ICONS = {"instant": "copy", "save": "save", "open": "edit", "gif": "image"}


def ending_label(ending: str) -> str:
    # "Open" is the editor, which is called Edit everywhere.
    if ending == "open":
        return tr("Edit")
    labels = {
        identifier: label
        for identifier, _glyph, label, _note in design.tokens.RECORD_DESTINATIONS
    }
    return labels.get(ending, labels[design.tokens.RECORD_AFTER_DEFAULT])


def endings() -> list[tuple[str, str, str]]:
    """(id, label, glyph) for each."""
    return [
        (identifier, ending_label(identifier), _ICONS[identifier])
        for identifier, *_ in design.tokens.RECORD_DESTINATIONS
    ]
