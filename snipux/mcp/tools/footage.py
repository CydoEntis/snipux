"""What the editing tools need to know of a recording before they cut it --
`player.footage`, with its refusal in the words an AI tool is given."""

from __future__ import annotations

from pathlib import Path

from snipux.player.footage import Footage
from snipux.player.footage import read_footage as _read

from ..toolbox import ToolError

__all__ = ["Footage", "read_footage"]


def read_footage(path: Path) -> Footage:
    try:
        return _read(path)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
