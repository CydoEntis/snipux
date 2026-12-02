"""What was clicked and pressed while a recording was made.

For as long as Snipux runs, and in no file: the recording is all that is kept.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Tap:
    """`at` seconds into the recording: a click, at so much of the way across
    it and down it, or the keys of a shortcut."""

    at: float
    place: tuple[float, float] | None = None
    keys: str = ""


class RememberedTaps:
    def __init__(self):
        self._taps: dict[Path, list[Tap]] = {}

    def keep(self, path: Path, taps: list[Tap]) -> None:
        if taps:
            self._taps[path.absolute()] = list(taps)

    def of(self, path: Path | None) -> list[Tap]:
        return [] if path is None else list(self._taps.get(path.absolute(), []))


session_taps = RememberedTaps()
