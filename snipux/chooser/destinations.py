"""What can happen after a capture, on each side."""

from __future__ import annotations

# The values each side accepts. `save` is a stills value too -- Settings can
# start a snip on it -- but it is annotating with another button in front.
_DESTINATIONS = {
    "stills": ("instant", "edit", "save", "review"),
    # There is no annotating a video in place; `open` is the player.
    "record": ("instant", "save", "open", "gif"),
}


def is_destination(kind: str, after: str) -> bool:
    return after in _DESTINATIONS[kind]
