"""The commands: look closer here, and at what was clicked."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QObject, QPointF, QRect, Signal

from ... import setup_desktop
from ...design import tokens
from ...recording.taps import Tap, session_taps
from ...shapes import Shape
from ..canvas import VideoCanvas
from ..edit import Edit
from . import fromtaps
from .path import ViewPath
from ...i18n import ntr, tr
from ...pro import gate

_HOLDS_S = 3.0
# How long ago a click may have been for it to be what is meant by "here".
_JUST_CLICKED_S = 1.5


class AddingCloseUps(QObject):
    """Shows the canvas closer too, while it plays."""

    # What was done, in words.
    said = Signal(str)

    def __init__(self, edit: Edit, canvas: VideoCanvas, parent: QObject | None = None):
        super().__init__(parent)
        self._edit = edit
        self._canvas = canvas
        canvas.follow(self.view_at)

    @property
    def taps(self) -> list[Tap]:
        duration = self._edit.trim.duration
        return [tap for tap in session_taps.of(self._edit.path) if tap.at < duration]

    def kept_rect(self) -> QRect:
        """What the crop keeps of the picture, in the video's own pixels."""
        return self._kept()

    def close_up_over(self, span: tuple[float, float]) -> Shape:
        """A zoom for `span`, round what was just clicked or the middle."""
        kept = self._kept()
        return fromtaps.close_up_at(self._here(kept), kept, span)

    def _kept(self) -> QRect:
        crop = self._canvas.crop
        return crop.whole if crop.kept is None else crop.kept

    def path(self) -> ViewPath | None:
        return self._path_of(self._edit.store.marks)

    def _path_of(self, marks: Sequence[Shape]) -> ViewPath | None:
        kept = self._kept()
        return None if kept.isEmpty() else ViewPath.of(marks, kept, self._edit.trim.within)

    def view_at(self, seconds: float):
        """In the whole picture's pixels, or None for all that is kept."""
        path = self.path()
        if path is None:
            return None
        view = path.at(self._edit.trim.within(seconds))
        return view.translated(QPointF(self._kept().topLeft()))

    # -- by hand -------------------------------------------------------------

    def add_here(self) -> None:
        """From the frame on screen, round what was just clicked or the
        middle of the picture, and selected: where and when are then dragged."""
        if not self._canvas.has_picture() or not gate.allow("close_ups", self._canvas):
            return
        kept, duration = self._kept(), self._edit.trim.duration
        start = max(0.0, self._canvas.shown_at - 0.4 / self._edit.trim.fps)
        mark = fromtaps.close_up_at(
            self._here(kept), kept, (start, max(start + 0.2, min(start + _HOLDS_S, duration)))
        )
        self._edit.store.add(mark)
        self._canvas.selection.select(mark)

    def _here(self, kept: QRect) -> QPointF:
        now = self._canvas.shown_at
        for tap in reversed(self.taps):
            if tap.place is not None and 0 <= now - tap.at <= _JUST_CLICKED_S:
                whole = self._canvas.crop.whole
                return QPointF(tap.place[0] * whole.width(), tap.place[1] * whole.height())
        return QPointF(kept.center())

    # -- what was clicked and pressed ----------------------------------------

    def close_up_on_clicks(self) -> None:
        if not gate.allow("close_ups", self._canvas):
            return
        self._place(
            fromtaps.close_ups(self.taps, self._canvas.crop.whole)[: fromtaps.MOST],
            "close-up",
        )

    def show_clicks(self) -> None:
        colour = setup_desktop.load_click_ring_colour()
        scales = {size: scale for size, _label, scale in tokens.CLICK_RING_SIZES}
        rings = fromtaps.rings(
            self.taps, self._canvas.crop.whole,
            None if colour == "accent" else colour,
            scales[setup_desktop.load_click_ring_size()],
        )
        self._place(rings, "click")

    def show_keys(self) -> None:
        marks = fromtaps.captions(
            self.taps, self._kept(), self.path(), self._edit.trim.within
        )
        self._place(marks, "shortcut")

    def _place(self, marks: list[Shape], kind: str) -> None:
        """Those there are already stay as they are, and are not added twice."""
        there = {(type(mark), mark.span) for mark in self._edit.store.marks}
        marks = [mark for mark in marks if (type(mark), mark.span) not in there]
        self._edit.store.add_all(marks)
        self.said.emit(_placed(kind, len(marks)))
        self._canvas.update()


def _placed(kind: str, count: int) -> str:
    """What adding `count` of `kind` says. Whole sentences, so each language
    can count them its own way."""
    if kind == "close-up":
        if not count:
            return tr("There are no more close-ups to add.")
        return ntr(
            "Added {n} close-up. Ctrl+Z undoes that.",
            "Added {n} close-ups. Ctrl+Z undoes that.", count,
        )
    if kind == "click":
        if not count:
            return tr("There are no more clicks to add.")
        return ntr(
            "Added {n} click. Ctrl+Z undoes that.",
            "Added {n} clicks. Ctrl+Z undoes that.", count,
        )
    if not count:
        return tr("There are no more shortcuts to add.")
    return ntr(
        "Added {n} shortcut. Ctrl+Z undoes that.",
        "Added {n} shortcuts. Ctrl+Z undoes that.", count,
    )
