"""What the window was at while it did not answer.

Python tells of every call as it begins and ends, those into Qt with it, on
the thread that is watched. Another thread that looked would keep Qt's objects
alive and free them where it must not, and `faulthandler` reads a stack that
is being changed: both took the process down. What runs without Python, as
painting the page and Qt's own media do, is what is left of a stall; whether
it was work or a wait is told by the time the thread was at work.
"""

from __future__ import annotations

import sys
import time

_WORTH_S = 0.004


class Reasons:
    """Made on the thread that is watched."""

    def __init__(self) -> None:
        self._open: list[tuple[float, str]] = []
        self._calls: list[tuple[float, float, str]] = []
        sys.setprofile(self._on_call)

    def _on_call(self, frame, event: str, what) -> None:
        now = time.perf_counter()
        if event in ("call", "c_call"):
            self._open.append((now, _name(frame, None if event == "call" else what)))
        elif self._open:
            # What was open when this began ends without having begun.
            start, name = self._open.pop()
            if now - start >= _WORTH_S:
                self._calls.append((start, now, name))

    def between(self, start: float, end: float) -> list[str]:
        """The calls that took a while, the longest first."""
        found = sorted(
            ((over - began) * 1000, (began - start) * 1000, name)
            for began, over, name in self._calls if began >= start and over <= end
        )
        return [f"{took:.0f} ms from {at:.0f}: {name}" for took, at, name in found[:-13:-1]]

    def stop(self) -> None:
        sys.setprofile(None)


def _name(frame, called) -> str:
    file = frame.f_code.co_filename.replace("\\", "/").rsplit("/", 1)[-1]
    where = f"{file}:{frame.f_code.co_name}"
    if called is None:
        return where
    return f"{getattr(called, '__qualname__', called)} in {where}:{frame.f_lineno}"
