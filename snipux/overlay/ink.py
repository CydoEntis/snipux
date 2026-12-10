"""The ink layer: the marks, the stroke being drawn, and the label being typed.

Window-local throughout, and clipped to the selection only when painted or
exported, so re-framing moves the clip over marks that never move.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor

from snipux.i18n import tr
from snipux.labeleditor import TextLabelEditor
from snipux.marks import MarkStore, begin_stroke, extend_stroke, snap_to_text
from snipux.overlay.inklayers import InkLayers
from snipux.overlay.part import OverlayPart
from snipux.shapes import (
    Callout,
    Highlighter,
    Pen,
    Shape,
    StepMarker,
    Text,
    finalize_mark,
    next_step_number,
)


class Ink(OverlayPart):
    def __init__(self, window):
        super().__init__(window)
        self.store = MarkStore(window)
        self.store.changed.connect(self._on_changed)
        # What a repaint composes from the frame and the committed marks.
        self.layers = InkLayers()
        # Marks and the field's host are in the same space here, so it
        # needs no mapping.
        self.text_editor = TextLabelEditor(window, self.store)
        self.text_editor.changed.connect(window.update)
        # The mark a drag is building. Never while a handle is being
        # dragged: one press starts one or the other.
        self.in_progress: Shape | None = None
        # A callout whose drag is done and whose text is being typed: not a
        # mark until the label editor commits words into it, and painted by
        # the editor until then.
        self.pending_callout: Callout | None = None
        # A label whose words are being typed again: the field stands in for
        # it until they are committed.
        self.retyped: Text | None = None
        # For the whole of an eraser press, so it can be swept.
        self.erasing = False
        # Every box Hide sensitive has put on this frame, whether or not it
        # is still among the marks. One that is not was taken off by the
        # user, and is never put back.
        self.auto_boxes: list[Shape] = []
        # "Hide marks": off the screen to look under them, never out of what
        # is copied or saved.
        self.hidden = False

    def set_hidden(self, hidden: bool) -> None:
        if hidden == self.hidden:
            return
        if hidden:
            self.text_editor.commit()
            self.window.markpick.deselect()
        self.hidden = hidden
        self.window.update()

    def reset(self) -> None:
        """A new frame: nothing drawn on the old one is kept, nor any label or
        callout still being typed."""
        self.text_editor.abandon()
        self.in_progress = None
        self.retyped = None
        self.erasing = False
        self.auto_boxes = []
        self.hidden = False
        # A fresh set, not only new marks: the base layer is keyed on the
        # frame's id, which a freed frame can hand on to its successor.
        self.layers = InkLayers()
        self.store.reset()

    def add(self, shape: Shape) -> None:
        """Append `shape`, whose points are window-local -- the space mouse
        events and the selection are in -- and never relative to the selection.
        That is what lets a re-frame leave every mark where it was drawn.
        """
        self.store.add(shape)

    @property
    def marks(self) -> tuple[Shape, ...]:
        """In paint order."""
        return self.store.marks

    def in_selection(self) -> list[Shape]:
        """The marks that can show inside the current selection: what the
        size chip counts and what Escape's first stage is for.

        Not all of `marks`. They live in window coordinates and are left
        where they were drawn when the selection is redrawn elsewhere, so
        that selecting the old area again brings them back -- which leaves
        ink in the store that is nowhere on screen.
        """
        if self.window.selection.rect is None:
            return []
        selection = QRectF(self.window.selection.rect)
        return self.layers.marks_in(self.marks, selection)

    def drawn_in_selection(self) -> list[Shape]:
        """`in_selection` without the boxes Hide sensitive put down: what
        Escape's first stage discards.
        """
        return [
            mark for mark in self.in_selection()
            if not any(mark is box for box in self.auto_boxes)
        ]

    def _on_changed(self) -> None:
        """The one place anything reacts to the ink changing, however the
        change arrived. A change is something to see.
        """
        self.hidden = False
        self.layers.marks_changed()
        self.window.bar_host.sync_history()
        self.window.update()

    @property
    def can_undo(self) -> bool:
        return self.store.can_undo

    @property
    def can_redo(self) -> bool:
        return self.store.can_redo

    def undo(self) -> None:
        self.store.undo()

    def redo(self) -> None:
        self.store.redo()

    def clear(self) -> None:
        """A step of history like any other: it is the most destructive button
        on the bar, and it sits next to redo.
        """
        if self.store.clear():
            self.window.notices.say(
                "trash", tr("Cleared all marks"), action=tr("Undo"), on_action=self.undo
            )

    def discard(self) -> None:
        """Escape's first stage. Unlike `clear` there is no undoing it: Escape is
        a leave-immediately gesture, not a button a mis-aimed click can land on.

        All but the boxes Hide sensitive put down. Nobody drew those, and
        the snip is still open and one key from being copied: dropping them
        with the ink let what they covered leave in it.
        """
        self.store.reset(keep=self.auto_boxes)
        self.window.notices.say("trash", tr("Ink discarded"))

    def empty(self) -> None:
        """Everything, with no toast: the snip is closing."""
        self.store.reset()

    def keep_automatic(self, old: Shape, new: Shape) -> None:
        """A box Hide sensitive put down stays one of its own once moved or
        restyled, so that Escape's discard does not uncover anything."""
        if any(box is old for box in self.auto_boxes):
            self.auto_boxes.append(new)

    def erase_at(self, point: QPointF) -> Shape | None:
        """Remove and return the topmost mark under `point` (window-local), or
        None: not every click lands on ink.
        """
        if self.hidden:
            return None
        return self.store.erase(point)

    def start_stroke(self, pos: QPointF) -> None:
        """Begin a mark for the tool in hand at `pos` (window-local): a drag
        for most, a whole mark on the press for a step, a label for text."""
        self.set_hidden(False)
        window = self.window
        # A label still open is finished first, and drawing lets go of
        # whatever was selected, that label included.
        self.text_editor.commit()
        window.markpick.deselect()
        tool = window.bar.active_tool
        style = window.tools.styles.of(tool)
        colour = QColor(style.colour)
        if tool == "step":
            self._add_selected(
                StepMarker(
                    colour=colour,
                    stroke_width=style.size,
                    point=pos,
                    number=next_step_number(self.marks),
                )
            )
            return
        if tool == "text":
            self._start_text_entry(pos, colour)
            return
        self.in_progress = begin_stroke(
            tool,
            pos,
            colour=colour,
            stroke_width=style.size,
            blur_strength=style.strength,
            fill=style.fill,
            dash=style.dash,
            stamp=style.stamp,
        )
        if self.in_progress is not None:
            window.update()  # something to show from the very first pixel

    def extend_stroke(self, pos: QPointF, constrain: bool = False) -> None:
        extend_stroke(self.in_progress, pos, constrain=constrain)
        self.window.update()

    def _add_selected(self, shape: Shape) -> None:
        """Add a mark just made and leave it selected, to be adjusted without
        a trip to Move."""
        self.add(shape)
        self.window.markpick.select(shape)

    def _start_text_entry(self, pos: QPointF, colour: QColor) -> None:
        """Open the label editor at `pos`."""
        style = self.window.tools.styles.of("text")
        look = Text(
            colour=colour,
            stroke_width=style.size,
            font=style.font,
            text_size=style.text_size,
            bold=style.bold,
            box=style.box,
        )
        self.text_editor.begin(
            pos, colour, style.size, look=look, on_commit=self._commit_label
        )

    def _commit_label(self, text: str) -> None:
        if text:
            self._add_selected(replace(self.text_editor.draft, text=text))

    def retype(self, mark: Text) -> None:
        """Type a label's words again."""
        self.text_editor.begin(
            mark.point,
            mark.colour,
            mark.stroke_width,
            look=mark,
            text=mark.text,
            on_commit=self._commit_retyped,
            on_abandon=self._stop_retyping,
        )
        # After `begin`, which commits whatever label was open before it.
        self.retyped = mark
        self.window.update()

    def _commit_retyped(self, text: str) -> None:
        """One step of undo for the words and the style together. No words
        left is the label deleted."""
        mark, self.retyped = self.retyped, None
        if mark is None or self.store.index_of(mark) < 0:
            return
        if not text:
            self.window.markpick.deselect()
            self.store.remove(mark)
            return
        new = replace(self.text_editor.draft, text=text)
        if new != mark:
            self.store.replace(mark, new)
        self.window.markpick.select(new if new != mark else mark)

    def _stop_retyping(self) -> None:
        self.retyped = None
        self.window.update()

    def start_callout_text_entry(self, shape: Callout) -> None:
        """Type into a just-dragged callout's body.

        `shape` is not in the mark store yet: committing adds it, once, with
        its text baked in, so undo removes body, tail and text together.
        """
        self.text_editor.begin(
            shape.text_rect().topLeft(),
            shape.colour,
            shape.stroke_width,
            on_commit=self._commit_callout,
            unseen=True,
        )
        # After `begin`, which commits whatever label was open before it --
        # another callout, as likely as not.
        self.pending_callout = shape
        self.window.update()

    def _commit_callout(self, text: str) -> None:
        """Words make it a mark. None, as with a Text label, leave nothing."""
        shape, self.pending_callout = self.pending_callout, None
        if shape is not None and text:
            self._add_selected(replace(shape, text=text))
        else:
            self.window.update()

    def end_stroke(self) -> None:
        """Commit the stroke as it stands, or drop one too small to mean. A
        callout is not a mark until it has words: see
        `start_callout_text_entry`."""
        window = self.window
        shape, self.in_progress = self.in_progress, None
        if shape is None:
            return
        committed = finalize_mark(shape)
        snaps_to_text = window.tools.styles.of("highlighter").snap == "text"
        if isinstance(committed, Highlighter) and snaps_to_text:
            # Against the frozen frame, never the live screen: the pixels
            # under the sweep are the ones the user was looking at.
            desk = window.desk
            committed = snap_to_text(
                committed, desk.frame.image, *desk.frame_scale(window.rect())
            )
        if isinstance(committed, Callout):
            self.start_callout_text_entry(committed)
        elif isinstance(committed, (Pen, Highlighter)):
            self.add(committed)
        elif committed is not None:
            self._add_selected(committed)
        else:
            # The live preview was showing up to the instant it ended.
            window.update()
