"""Why ffmpeg failed, out of what it printed."""

from __future__ import annotations

_TELLING = (
    "not divisible", "invalid", "no such", "unable", "could not", "unsupported"
)


class Diagnosis:
    """The diagnosis and the epitaph are different lines, and ffmpeg prints
    the diagnosis first: "width not divisible by 2" comes several lines
    before "Conversion failed!". Keeping only the tail reported the epitaph,
    which tells the user nothing.
    """

    def __init__(self):
        self._tail: list[str] = []
        self._found = ""

    def read(self, text: str) -> None:
        for line in text.splitlines():
            line = line.strip()
            if not line:
                continue
            if any(word in line.lower() for word in _TELLING):
                self._found = self._found or line
            self._tail = (self._tail + [line])[-6:]

    def reason(self, otherwise: str) -> str:
        last = self._tail[-1] if self._tail else otherwise
        return (self._found or last).strip()[:160]
