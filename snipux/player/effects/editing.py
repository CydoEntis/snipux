"""Which effect is selected, and adding, changing and removing them."""

from __future__ import annotations


from PySide6.QtCore import QObject, Signal

from ...design import tokens
from ...i18n import tr
from ...pro import gate
from ..canvas import VideoCanvas
from ..closeups.adding import AddingCloseUps
from ..edit import Edit
from ..marktimes import MarkTimes
from ..speed import Stretch
from ..trimsteps import TrimHistory
from . import adding
from .kinds import PRO_KINDS, kind_of
from .model import Segment, of_mark, segments
from .moving import move_trims, moved

_M = tokens.PlayerMetric


class Effects(QObject):
    """A zoom, a hide or a mark is selected when it is selected on the
    picture; a cut or a change of speed only here."""

    # The trim was changed: marks report their own changes.
    trimmed = Signal()
    selectionChanged = Signal()
    said = Signal(str)
    refused = Signal(str)

    def __init__(
        self,
        edit: Edit,
        canvas: VideoCanvas,
        history: TrimHistory,
        close_ups: AddingCloseUps,
        mark_times: MarkTimes,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._edit = edit
        self._trim = edit.trim
        self._canvas = canvas
        self._history = history
        self._close_ups = close_ups
        self._mark_times = mark_times
        # ("cut" or "speed" or "slow", its number) where one is selected.
        self._picked: tuple[str, int] | None = None
        self._drag: tuple[str, float] | None = None
        self._before = None

    # -- what there is -----------------------------------------------------

    def all(self) -> list[Segment]:
        return segments(self._trim, self._edit.store.marks, self._canvas.selected)

    @property
    def count(self) -> int:
        return sum(segment.kind != "mark" for segment in self.all())

    @property
    def selected(self) -> Segment | None:
        mark = self._canvas.selected
        if mark is not None:
            return of_mark(mark, self._trim.duration)
        if self._picked is None:
            return None
        kind, index = self._picked
        # An undo can take away what was selected.
        return next(
            (s for s in self.all() if s.index == index and (s.kind == "cut") == (kind == "cut")),
            None,
        )

    # -- selecting ----------------------------------------------------------

    def select(self, segment: Segment | None) -> None:
        mark = None if segment is None else segment.mark
        self._picked = (
            None if segment is None or mark is not None else (segment.kind, segment.index)
        )
        if mark is not None or self._canvas.selected is not None:
            self._canvas.selection.select(mark)
        self.selectionChanged.emit()

    def let_go_of_trim(self) -> None:
        """Something on the picture has been selected instead."""
        self._picked = None

    # -- adding and removing --------------------------------------------------

    def add(self, kind_id: str, at: float | None = None) -> None:
        """At the playhead, or round `at` where it was dropped there."""
        if self._trim.duration <= 0 or not self._may_add(kind_id):
            return
        span = adding.new_span(
            self._trim, kind_id, self._trim.position if at is None else at,
            centred=at is not None,
        )
        if kind_id in ("zoom", "hide"):
            self._add_mark(kind_id, span)
        elif not self._add_trim(kind_id, span):
            self.refused.emit(tr("That would leave nothing of the recording"))
            return
        name = kind_of(kind_id).name
        self.said.emit(
            tr("{name} added at the playhead", name=name) if at is None
            else tr("{name} added", name=name)
        )

    def _may_add(self, kind_id: str) -> bool:
        feature = PRO_KINDS.get(kind_id)
        return feature is None or gate.allow(feature, self._canvas)

    def _add_trim(self, kind_id: str, span: tuple[float, float]) -> bool:
        with self._history.step():
            index = adding.add_trim(self._trim, kind_id, span)
        if index is None:
            return False
        if self._canvas.selected is not None:
            self._canvas.selection.select(None)
        self._picked = (kind_id, index)
        self.trimmed.emit()
        self.selectionChanged.emit()
        return True

    def _add_mark(self, kind_id: str, span: tuple[float, float]) -> None:
        if kind_id == "zoom":
            if not self._canvas.has_picture():
                return
            mark = self._close_ups.close_up_over(span)
        else:
            mark = adding.hide_box(self._close_ups.kept_rect(), span)
        self._picked = None
        self._edit.store.add(mark)
        self._canvas.selection.select(mark)
        self.selectionChanged.emit()

    def remove_selected(self) -> bool:
        segment = self.selected
        if segment is None:
            return False
        if segment.mark is not None:
            return self._canvas.selection.delete()
        with self._history.step():
            items = self._trim.cuts if segment.kind == "cut" else self._trim.stretches
            del items[segment.index]
        self._picked = None
        self.trimmed.emit()
        self.selectionChanged.emit()
        return True

    def set_times(self, times: float) -> None:
        """How fast the selected change of speed goes."""
        segment = self.selected
        if segment is None or segment.kind not in ("speed", "slow"):
            return
        if times > 1 and not self._may_add("speed"):
            return
        with self._history.step():
            self._trim.stretches[segment.index] = Stretch(segment.start, segment.end, times)
        self._picked = ("speed" if times > 1 else "slow", segment.index)
        self.trimmed.emit()
        self.selectionChanged.emit()

    # -- dragging -------------------------------------------------------------

    def begin_drag(self, segment: Segment, grip: str, seconds: float) -> None:
        self.select(segment)
        self._drag = (grip, seconds - segment.start)
        self._before = self._history.snapshot()

    def drag(self, seconds: float) -> float | None:
        """Take what is being dragged to `seconds`. The time the drag is of
        now, for the picture to show, or None where nothing moved."""
        segment = self.selected
        if self._drag is None or segment is None:
            return None
        grip, held = self._drag
        if segment.mark is not None:
            span = moved(
                (segment.start, segment.end), grip, seconds, held,
                (0.0, self._trim.duration), _M.MIN_SPAN_S,
            )
            self._mark_times.set_span(*span, merging="span")
        else:
            span = move_trims(self._trim, segment.kind, segment.index, grip, seconds, held)
            if span is None:
                return None
            self.trimmed.emit()
        return span[1] if grip == "out" else span[0]

    def end_drag(self) -> None:
        if self._drag is None:
            return
        self._drag = None
        self._history.record_since(self._before)
