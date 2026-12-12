"""The ink layer: the marks on a document, in paint order.

Deliberately Qt-light and geometry-agnostic. The store knows nothing about
selections, images, zoom or coordinate spaces -- a `Shape`'s points are in
whatever space its owner draws in (window coordinates for the overlay, image
coordinates for the review window, per the design) and the store never looks
at them except to hit-test, which the shapes do themselves.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QPointF, Signal

from snipux.shapes import Shape

from .history import MarkAction, MarkHistory


class MarkStore(QObject):
    """The ink layer: an ordered list of marks plus one undo/redo history
    that every kind of change takes its turn in.

    Draw order is paint order, and `erase` walks it back to front so an
    overlap resolves to whichever mark is actually visible at that pixel.

    `changed` fires on every mutation. Owners connect it to whatever they
    need to keep in step -- a repaint, the floating bar's undo/redo
    buttons, a dirty flag in a footer -- rather than each mutating method
    knowing about any of them.
    """

    changed = Signal()

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._marks: list[Shape] = []
        self._history = MarkHistory()

    # -- reading ---------------------------------------------------------

    @property
    def marks(self) -> tuple[Shape, ...]:
        """Contents in paint order. A copy, so a caller iterating cannot be
        surprised by a mutation mid-loop.
        """
        return tuple(self._marks)

    def __len__(self) -> int:
        return len(self._marks)

    def __bool__(self) -> bool:
        return bool(self._marks)

    @property
    def can_undo(self) -> bool:
        return self._history.can_undo

    @property
    def can_redo(self) -> bool:
        return self._history.can_redo

    # -- mutating --------------------------------------------------------

    def add(self, shape: Shape) -> None:
        """Append `shape`."""
        self._history.record(MarkAction("add", len(self._marks), shape))
        self._marks.append(shape)
        self.changed.emit()

    def add_all(self, shapes) -> None:
        """Append every shape in `shapes`, in order, as one step of history.

        For marks placed together rather than drawn one by one -- the boxes
        automatic hiding puts down in a single pass. Undoing that should
        take them all away at once: needing one undo per box would make a
        wrong batch of twelve cost twelve presses to get rid of.

        An empty batch is not a step and emits nothing.
        """
        batch = tuple(shapes)
        if not batch:
            return
        self._history.record(MarkAction("add_all", len(self._marks), batch))
        self._marks.extend(batch)
        self.changed.emit()

    def erase(self, point: QPointF, slack: float = 0.0, *, among=None) -> Shape | None:
        """Remove and return the topmost mark under `point`, or None.

        Back to front, so an overlap resolves to the visible one. A miss
        removes nothing and raises nothing -- not every click lands on ink.

        `slack` widens the click into a small ring of probes, in the same
        units the marks are in. A shape's hit tolerance is fixed in document
        units, so on a view that scales the document down -- the review
        window at anything under 100% -- it shrinks to a couple of screen
        pixels and a thin outline becomes almost unclickable. Callers that
        scale pass the slack that restores it.

        Two passes, and the order is the point. Outlines first, all of them,
        so clicking near a mark inside a box still takes the mark. Only when
        nothing anywhere was hit does the second pass consider enclosed
        areas, so clicking the empty middle of a box takes the box rather
        than doing nothing at all -- which is what made the eraser look like
        it only worked on freehand strokes.
        """
        shape = self.mark_at(point, slack, among=among)
        if shape is not None:
            self.remove(shape)
        return shape

    def mark_at(
        self, point: QPointF, slack: float = 0.0, *, among=None
    ) -> Shape | None:
        """The mark `erase` would take. `among`, when given, says of each
        mark whether it is one to consider -- on a recording, whether it is
        on screen."""
        probes = [point]
        if slack > 0:
            probes += [
                QPointF(point.x() + dx * slack, point.y() + dy * slack)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                               (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7))
            ]

        for test in (lambda s, pt: s.hit_test(pt), lambda s, pt: s.interior_hit_test(pt)):
            for index in range(len(self._marks) - 1, -1, -1):
                shape = self._marks[index]
                if among is not None and not among(shape):
                    continue
                if any(test(shape, probe) for probe in probes):
                    return shape
        return None

    def index_of(self, shape: Shape) -> int:
        """Where `shape` itself is, and not a mark equal to it, or -1."""
        return next(
            (index for index, mark in enumerate(self._marks) if mark is shape), -1
        )

    def remove(self, shape: Shape) -> None:
        index = self.index_of(shape)
        if index < 0:
            return
        self._marks.pop(index)
        self._history.record(MarkAction("erase", index, shape))
        self.changed.emit()

    def replace(self, old: Shape, new: Shape, *, merging: str = "") -> None:
        """Put `new` where `old` is, as one step.

        `merging` names what is being changed: a step for the same thing
        that ended on `old` is carried on rather than followed by another,
        so that a slider dragged through ten sizes is undone at once.
        """
        index = self.index_of(old)
        if index < 0:
            return
        self._history.record_replace(index, old, new, merging)
        self._marks[index] = new
        self.changed.emit()

    def restack(self, shape: Shape, *, to_front: bool) -> bool:
        """Draw `shape` over every other mark, or under them, as one step.
        False when it is not here or is there already."""
        index = self.index_of(shape)
        to = len(self._marks) - 1 if to_front else 0
        if index < 0 or index == to:
            return False
        self._marks.insert(to, self._marks.pop(index))
        self._history.record(MarkAction("restack", index, (to, shape)))
        self.changed.emit()
        return True

    def clear(self) -> bool:
        """Empty the list as a single undoable step. False if there was
        nothing to clear, so a caller knows whether to toast.

        Clear takes its turn in the general history rather than dropping
        everything outright: it sits in the same bar as undo and redo, and
        is the most destructive button in the tool.
        """
        if not self._marks:
            return False
        self._history.record(MarkAction("clear", 0, tuple(self._marks)))
        self._marks = []
        self.changed.emit()
        return True

    def record_other(self, step) -> None:
        """A change to the document besides its marks, already made, as a
        step in the same history: Ctrl+Z takes back whichever came last.
        `step` has `undo()` and `redo()`, which put it back and make it
        again."""
        self._history.record(MarkAction("other", len(self._marks), step))
        self.changed.emit()

    def reset(self, keep=()) -> None:
        """Drop every mark and both stacks outright, with no way back.

        Esc's discard, not the bar's clear: a leave-immediately gesture,
        not a button sitting next to undo where a mis-aimed click is easy.

        `keep` is marks, compared by identity, that stay. What is kept
        becomes the one step left in the history, so a single undo still
        takes it away.
        """
        kept = [mark for mark in self._marks if any(mark is one for one in keep)]
        self._marks = kept
        self._history.restart(tuple(kept))
        self.changed.emit()

    def undo(self) -> None:
        """Invert the newest action. A no-op with nothing to undo."""
        if self._history.undo(self._marks):
            self.changed.emit()

    def redo(self) -> None:
        """Replay the newest undone action."""
        if self._history.redo(self._marks):
            self.changed.emit()
