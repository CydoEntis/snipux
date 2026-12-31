"""Seeing when something is first drawn, and for how long nothing could be."""

from __future__ import annotations

import os
import time

from PySide6.QtCore import QEvent, QEventLoop, QObject, QTimer
from PySide6.QtWidgets import QWidget

from .reasons import Reasons

_LOOK_AGAIN_MS = 8
# Drawn: there is something on the page, and it has had a frame since.
_ON_THE_PAGE = "document.querySelectorAll('button, [role=button], input, svg').length"


def spin(ms: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def until(is_so, limit_ms: int) -> float | None:
    """When `is_so()` first was."""
    deadline = time.perf_counter() + limit_ms / 1000
    while time.perf_counter() < deadline:
        if is_so():
            return time.perf_counter()
        spin(1)
    return None


class FirstPaint(QObject):
    def __init__(self, widget: QWidget):
        super().__init__(widget)
        self.at: float | None = None
        widget.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if self.at is None and event.type() == QEvent.Type.Paint:
            self.at = time.perf_counter()
        return False


class Stalls(QObject):
    """The longest the interface did not answer."""

    def __init__(self):
        super().__init__()
        self.longest_ms = 0.0
        self._last = time.perf_counter()
        self._timer = QTimer(self, interval=1)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self) -> None:
        now = time.perf_counter()
        self.longest_ms = max(self.longest_ms, (now - self._last) * 1000)
        self._last = now

    def stop(self) -> float:
        self._timer.stop()
        return round(self.longest_ms)


class Gaps(Stalls):
    """Every time the interface did not answer, not only the longest."""

    WORTH_MS = 60

    def __init__(self):
        self.gaps: list[tuple[float, float]] = []
        self.why: list[dict] = []
        self._worked = time.thread_time()
        # Looking costs a little, so only where it is asked for.
        self._reasons = Reasons() if os.environ.get("SNIPUX_SPEED_WHY") else None
        super().__init__()

    def _tick(self) -> None:
        now = time.perf_counter()
        gone = (now - self._last) * 1000
        worked = time.thread_time()
        if gone >= self.WORTH_MS:
            self.gaps.append((now, gone))
            if self._reasons is not None:
                self.why.append({
                    "over": now, "gone": round(gone), "worked": round((worked - self._worked) * 1000),
                    "at": self._reasons.between(self._last, now),
                })
        self._worked = worked
        super()._tick()

    @property
    def last(self) -> float:
        return self.gaps[-1][0] if self.gaps else 0.0

    def after(self, at: float) -> dict:
        """What came after `at`, and how long after it the last was over."""
        late = [(over, gone) for over, gone in self.gaps if over > at + 0.001]
        return {
            "then_stalls": len(late), "then_longest": round(max((g for _o, g in late), default=0)),
            "then_stalled": round(sum(gone for _over, gone in late)),
            "settled": round((late[-1][0] - at) * 1000) if late else 0,
        }

    def stop(self, start: float) -> dict:
        """The longest, all of them together, and when the last was over."""
        longest = super().stop()
        if self._reasons is not None:
            self._reasons.stop()
        why = [{**each, "over": round((each["over"] - start) * 1000)} for each in self.why]
        return {
            **({"why": why} if why else {}),
            "stall": longest, "stalled": round(sum(gone for _at, gone in self.gaps)),
            "answers_from": round((self.gaps[-1][0] - start) * 1000) if self.gaps else 0,
        }


class PageDrawn(QObject):
    """When the page over a window first shows its controls."""

    def __init__(self, skin: QWidget):
        super().__init__(skin)
        self._skin = skin
        self.at: float | None = None
        self._ask()

    def _ask(self) -> None:
        self._skin.page().runJavaScript(_ON_THE_PAGE, 0, self._answered)

    def _answered(self, controls) -> None:
        if controls:
            self.at = time.perf_counter()
        else:
            QTimer.singleShot(_LOOK_AGAIN_MS, self._ask)
