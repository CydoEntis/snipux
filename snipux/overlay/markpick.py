"""The mark that is selected on the overlay, and what is done to it there:
taken hold of, moved, resized, restyled, deleted, and a label typed again.

The style popup and the text bar both change it through `set_style`.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter

from snipux import design, markedit
from snipux.marks import ToolStyle
from snipux.overlay import markzones
from snipux.overlay.markdrag import MarkDrag
from snipux.overlay.markframe import paint_mark_frame
from snipux.overlay.part import OverlayPart
from snipux.overlay.textbarhost import TextBarHost
from snipux.shapes import Shape, Text

_DELETE_KEYS = (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
_CONTROL = Qt.KeyboardModifier.ControlModifier


class MarkPick(OverlayPart):
    # Another mark is selected or none is, or the selected one or a style
    # default changed through here.
    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self._selected: Shape | None = None
        # Where it is in the store, and how many marks there were: an undo
        # puts another object in its place.
        self._place = (-1, 0)
        self._drag: MarkDrag | None = None
        self._drags = 0
        self._listening = False
        self.text_bar = TextBarHost(window, self)
        window.ink.store.changed.connect(self._follow_store)
        editor = window.ink.text_editor
        editor.key_filter = self._typing_key
        editor.changed.connect(self._sync_text_bar)

    # -- what is selected ----------------------------------------------------

    @property
    def selected(self) -> Shape | None:
        """The selected mark, or None -- also once an undo has taken it."""
        mark = self._selected
        if mark is not None and self.window.ink.store.index_of(mark) < 0:
            return None
        return mark

    def select(self, mark: Shape | None) -> None:
        if mark is self._selected:
            return
        self._listen()
        self._selected = mark
        self._remember_place()
        self.window.update()
        self.changed.emit()
        self._sync_text_bar()

    def deselect(self) -> bool:
        """Let the selected mark go, and say whether there was one."""
        had = self.selected is not None
        self.select(None)
        return had

    def is_live(self) -> bool:
        """Whether marks can be worked on at all: there is a selection, and
        it is a screenshot's."""
        window = self.window
        return (
            window.selection.rect is not None
            and not window.recording.armed
            and window.chooser.kind != "record"
        )

    def _listen(self) -> None:
        """The rail is built after this part is, so it is heard from the
        first time there is anything to tell it about."""
        if not self._listening:
            self._listening = True
            self.window.bar.toolSelected.connect(self._on_tool)

    def _on_tool(self, tool: str) -> None:
        # Move is how a selected mark is worked on; any other tool is on to
        # the next one.
        if tool != design.tokens.SELECT_TOOL:
            self.deselect()

    def _remember_place(self) -> None:
        store = self.window.ink.store
        mark = self._selected
        self._place = (-1 if mark is None else store.index_of(mark), len(store))

    def _follow_store(self) -> None:
        """Stay on the mark through an undo or redo of a change to it."""
        mark = self._selected
        if mark is None:
            return
        store = self.window.ink.store
        if store.index_of(mark) < 0:
            at, count = self._place
            then = store.marks[at] if len(store) == count and at >= 0 else None
            if type(then) is not type(mark):
                self.select(None)
                return
            self._selected = then
            self.changed.emit()
        self._remember_place()
        self._sync_text_bar()

    def _sync_text_bar(self) -> None:
        if self.window.ink.text_editor.draft is not None or self.selected is not None:
            self.text_bar.sync()
        else:
            self.text_bar.hide()

    # -- styling it ----------------------------------------------------------

    def style_tool(self) -> str | None:
        """The tool whose style is being shown: a label being typed's, the
        selected mark's, else the one in hand."""
        if self.window.ink.text_editor.draft is not None:
            return "text"
        mark = self.selected
        return markedit.tool_of(mark) if mark is not None else self.window.bar.active_tool

    def style(self) -> ToolStyle:
        """The own style of the label being typed or of the selected mark,
        else the default of the tool in hand."""
        mark = self.window.ink.text_editor.draft or self.selected
        if mark is not None:
            return markedit.style_of(mark)
        return self.window.tools.styles.of(self.window.bar.active_tool)

    def set_style(self, *, merging: str = "", **changes) -> None:
        """Change `ToolStyle` fields on the label being typed or the selected
        mark, if there is one, and make them the tool's default.

        `merging` names a slider being dragged, so the whole drag is one undo
        step (`MarkStore.replace`).
        """
        tool = self.style_tool()
        if tool is None:
            return
        self.window.tools.styles.update(tool, **changes)
        editor = self.window.ink.text_editor
        if editor.draft is not None:
            editor.restyle(replace(markedit.style_of(editor.draft), **changes))
        elif self.selected is not None:
            self._restyle(self.selected, changes, merging)
        self.changed.emit()
        self._sync_text_bar()

    def _restyle(self, mark: Shape, changes: dict, merging: str) -> None:
        new = markedit.styled(mark, replace(markedit.style_of(mark), **changes))
        if new == mark:
            return
        self._selected = new
        self.window.ink.store.replace(mark, new, merging=merging)
        self.window.ink.keep_automatic(mark, new)

    # -- the pointer -----------------------------------------------------------

    @property
    def is_dragging(self) -> bool:
        return self._drag is not None

    def _grabbing(self) -> bool:
        """Whether the tool in hand lets a press take a mark. The eraser
        and the eyedropper are for the press itself."""
        window = self.window
        return (
            self.is_live()
            and not window.ink.hidden
            and not window.tools.eraser_active
            and not window.eyedropper.active
        )

    def _target(self, pos: QPointF) -> tuple[Shape, str] | None:
        """The mark a press at `pos` takes, and the handle it takes it by:
        the selected mark's handles first, then whatever is grabbed."""
        # Only Move takes a mark, and the Text tool a label to type again: any
        # other drawing tool starts a new mark on any press.
        tool = self.window.bar.active_tool
        if tool not in (design.tokens.SELECT_TOOL, design.tokens.TEXT_TOOL):
            return None
        mark = self.selected
        if mark is not None:
            handle = markzones.handle_at(mark, pos)
            if handle is not None:
                return mark, handle
        # Ink outside the selection is not on screen to be taken.
        if not QRectF(self.window.selection.rect).contains(pos):
            return None
        if mark is not None and markzones.grabs(mark, pos):
            return mark, ""
        marks = self.window.ink.marks
        if tool == design.tokens.TEXT_TOOL:
            found = markzones.grab_at(marks, pos)
        elif self.window.selection.handle_at(pos) is not None:
            # With Move, the frame's own handles come before a mark's inside.
            found = markzones.grab_at(marks, pos)
        else:
            found = markzones.body_at(marks, pos)
        return None if found is None else (found, "")

    def press(self, pos: QPointF) -> bool:
        """A left press, window-local, before the selection's handles or the
        tool in hand see it. True takes it."""
        if not self._grabbing():
            return False
        self._listen()
        # A press anywhere on the picture ends the label being typed.
        self.window.ink.text_editor.commit()
        target = self._target(pos)
        if target is None:
            self.deselect()
            return False
        mark, handle = target
        was_selected = mark is self.selected
        self.select(mark)
        self._drags += 1
        self._drag = MarkDrag(mark, handle, pos, self._drags, was_selected)
        return True

    def drag(self, pos: QPointF, constrain: bool) -> None:
        """A move while `is_dragging`."""
        drag = self._drag
        if drag is None or self.window.ink.store.index_of(drag.mark) < 0:
            return
        changed = drag.to(pos)
        if changed is None:
            return
        self._selected = changed
        drag.put(self.window.ink.store, changed)
        self.changed.emit()

    def release(self) -> None:
        """The drag ended, however it ended."""
        drag, self._drag = self._drag, None
        if drag is None:
            return
        if drag.moved:
            self.window.ink.keep_automatic(drag.origin, drag.mark)
        elif isinstance(drag.mark, Text) and not drag.handle and (
            drag.was_selected or self.window.bar.active_tool == "text"
        ):
            self.window.ink.retype(drag.mark)

    def double_click(self, pos: QPointF) -> bool:
        if not self._grabbing():
            return False
        target = self._target(pos)
        if target is None or not isinstance(target[0], Text):
            return False
        self.select(target[0])
        self.window.ink.retype(target[0])
        return True

    def cursor(self, pos: QPointF) -> Qt.CursorShape | None:
        """The pointer over `pos`, or None where nothing here is under it."""
        if self._drag is not None:
            handle = self._drag.handle
            return markedit.cursor(handle) if handle else Qt.CursorShape.SizeAllCursor
        ink = self.window.ink
        if not self._grabbing() or ink.in_progress is not None:
            return None
        if self.window.reframing.handle is not None:
            return None
        target = self._target(pos)
        if target is None:
            return None
        mark, handle = target
        if handle:
            return markedit.cursor(handle)
        if isinstance(mark, Text) and self.window.bar.active_tool == "text":
            return Qt.CursorShape.IBeamCursor
        return Qt.CursorShape.SizeAllCursor

    # -- the keys ------------------------------------------------------------

    def key(self, event: QKeyEvent) -> bool:
        """A key no text field wanted. Escape never comes here: it is
        `deselect`, in its turn."""
        if not self.is_live():
            return False
        if self._is_bold_key(event) and self.style_tool() == "text":
            self.set_style(bold=not self.style().bold)
            return True
        mark = self.selected
        if mark is None or event.key() not in _DELETE_KEYS or event.modifiers() & _CONTROL:
            return False
        self.deselect()
        self.window.ink.store.remove(mark)
        return True

    def _typing_key(self, event: QKeyEvent) -> bool:
        """A key in the label being typed, before the field has it. Escape
        finishes a label and keeps its words; a callout's still goes to the
        window, which drops them, and so does one with a menu to close."""
        if self.window.ink.text_editor.draft is None:
            return False
        if self._is_bold_key(event):
            self.set_style(bold=not self.style().bold)
            return True
        if event.key() != Qt.Key.Key_Escape or self.window.popups.is_open:
            return False
        self.window.ink.text_editor.commit()
        return True

    def _is_bold_key(self, event: QKeyEvent) -> bool:
        return event.key() == Qt.Key.Key_B and event.modifiers() == _CONTROL

    # -- painting ------------------------------------------------------------

    def paint(self, painter: QPainter) -> None:
        """The selected mark's frame and handles, over the ink."""
        mark = self.selected
        # Only Move works a mark, so only Move shows its handles.
        if (
            mark is None
            or not self.is_live()
            or mark is self.window.ink.retyped
            or self.window.bar.active_tool != design.tokens.SELECT_TOOL
        ):
            return
        paint_mark_frame(painter, mark)
