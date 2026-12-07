"""The steps taken so far, and their pictures being made."""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import QPoint, QPointF, QRectF
from PySide6.QtGui import QImage

from snipux.app.recorder.placement import screen_for
from snipux.app.screens import Screens
from snipux.capture import BackendRegistry, Frame
from snipux.worker import Worker

if TYPE_CHECKING:
    from snipux.guide import Step


@dataclass(eq=False)
class _Taken:
    step: Step | None = None


class StepTaker:
    """Grabs on this thread and writes each picture small on another."""

    def __init__(self, registry: BackendRegistry, screens: Screens):
        self._registry = registry
        self._screens = screens
        self._taken: list[_Taken] = []
        self._worker: Worker | None = None

    @property
    def count(self) -> int:
        return len(self._taken)

    @property
    def is_full(self) -> bool:
        from snipux.guide.steps import MOST_STEPS

        return self.count >= MOST_STEPS

    def take(self, at: QPoint | None) -> None:
        """The screen that was clicked, `at` logical, or the main one. Raises
        CaptureError."""
        frame = self._grab()
        screen = screen_for(
            None if at is None else QRectF(at.x(), at.y(), 1, 1), self._screens.geometries()
        )
        shown = frame if screen is None else frame.crop(screen)
        spot = None if at is None else _in_pixels(shown, at)
        taken = _Taken()
        self._taken.append(taken)
        if self._worker is None:
            self._worker = Worker("snipux-steps")
        self._worker.run(partial(_make, taken, shown.image, spot), _nothing)

    def undo(self) -> None:
        if self._taken:
            self._taken.pop()

    def finish(self, then) -> None:
        """`then` is given the steps, once they are all made."""
        if self._worker is None:
            then([])
            return
        worker, self._worker = self._worker, None
        taken, self._taken = self._taken, []
        worker.run(_nothing, lambda _result, _error: then(_made(taken)))
        worker.stop()

    def finish_now(self, seconds: float) -> list[Step]:
        """Blocks until they are made, for no longer than that."""
        taken, self._taken = self._taken, []
        worker, self._worker = self._worker, None
        if worker is None:
            return []
        worker.wait_for(_nothing, seconds)
        worker.stop()
        return _made(taken)

    def drop(self) -> None:
        self._taken = []
        if self._worker is not None:
            self._worker.stop()
            self._worker = None

    def _grab(self) -> Frame:
        """By a backend nobody notices where there is one: a flash at every
        click is no way to show somebody something."""
        quiet = BackendRegistry(self._registry.unnoticed())
        return (quiet if len(quiet) else self._registry).capture()


def _nothing(*_answer) -> None:
    pass


def _make(taken: _Taken, picture: QImage, spot: QPointF | None) -> None:
    """Worker thread."""
    from snipux.guide.steps import make_step

    taken.step = make_step(picture, spot)


def _made(taken: list[_Taken]) -> list[Step]:
    return [each.step for each in taken if each.step is not None]


def _in_pixels(frame: Frame, at: QPoint) -> QPointF:
    across = frame.image.width() / frame.logical_size.width()
    down = frame.image.height() / frame.logical_size.height()
    offset = QPointF(at) - frame.logical_origin
    return QPointF(offset.x() * across, offset.y() * down)
