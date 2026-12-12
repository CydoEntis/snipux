"""What the pop-up changes: the next mark of the tool in hand, or the mark
that is selected."""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

from ... import markedit, setup_desktop
from ...annotate.canvas import InkCanvas
from ...i18n import tr
from ...popovers.options import ToolPopup
from . import sizes, spec
from .rail import ToolRail
from .states import mark_state, tool_state
from .styles import EditorStyles

# How far from the original a duplicate lands, in the picture's pixels.
_DUPLICATE_STEP = QPointF(16, 16)


class RailStyling:
    def __init__(self, canvas: InkCanvas, rail: ToolRail, styles: EditorStyles):
        self._canvas = canvas
        self._rail = rail
        self.styles = styles
        # This can be the first window a session opens, so it seeds from
        # Settings too.
        styles.configure(*setup_desktop.load_style_defaults())
        styles.update("stamp", stamp=setup_desktop.load_last_stamp())
        self.popover = ToolPopup(canvas, spec.PALETTE)
        self._connect()

    def _connect(self) -> None:
        popup = self.popover
        popup.colourPicked.connect(self.pick_colour)
        popup.customRequested.connect(self.choose_custom)
        popup.valueChanged.connect(self.set_value)
        popup.stepped.connect(self.step)
        popup.shapePicked.connect(self.switch_tool)
        popup.fillPicked.connect(self.pick_fill)
        popup.headsPicked.connect(self.pick_heads)
        popup.modePicked.connect(self.pick_mode)
        popup.stampPicked.connect(self.pick_stamp)
        popup.actionPicked.connect(self.act)
        popup.dashToggled.connect(self.toggle_dash)
        popup.resized.connect(self.place)

    # -- open and shut -------------------------------------------------------

    def is_open(self) -> bool:
        return not self.popover.isHidden()

    def open(self) -> None:
        self.refresh()
        if self.popover.state.is_empty or not self._canvas.is_annotating():
            self.close()
            return
        self.popover.show()
        self.popover.raise_()
        self.place()

    def close(self) -> None:
        self.popover.hide()

    def place(self) -> None:
        tool = self._rail.active_tool
        if tool is None:
            return
        self.popover.place(
            self._rail.button_rect(tool, self._canvas),
            self._rail.geometry(),
            QRectF(self._canvas.rect()),
        )

    # -- what it shows -------------------------------------------------------

    def refresh(self) -> None:
        mark = self._canvas.selected
        if mark is not None:
            self.popover.set_state(mark_state(mark, self.styles))
            return
        store = self._canvas.store
        self.popover.set_state(
            tool_state(self._rail.active_tool, self.styles, has_marks=len(store) > 0)
        )

    def follow_tool(self) -> None:
        self.close()
        self.refresh()

    def follow_selection(self) -> None:
        """Selecting a mark opens the pop-up on it."""
        if self._canvas.selected is not None:
            self.open()
            return
        if self._rail.active_tool == spec.SELECT:
            self.close()
        self.refresh()

    # -- changing --------------------------------------------------------------

    def pick_colour(self, colour: str) -> None:
        mark = self._canvas.selected
        if mark is None:
            self.styles.update(self._rail.active_tool, colour=colour)
        elif markedit.tool_of(mark) in spec.COLOURED:
            self._canvas.selection.replace(replace(mark, colour=QColor(colour)))
        self.refresh()

    def choose_custom(self) -> None:
        current = self.popover.state.colour or spec.DEFAULT_COLOUR
        chosen = QColorDialog.getColor(QColor(current), self._canvas, tr("Custom colour"))
        # An invalid colour is what Cancel returns.
        if chosen.isValid():
            self.pick_colour(chosen.name())

    def set_value(self, value: int) -> None:
        size = self.popover.state.size
        if size is None:
            return
        mark = self._canvas.selected
        if mark is None:
            self.styles.update(self._rail.active_tool, **sizes.style_fields(size, value))
        else:
            # A slider's every step is not a step of its own to undo.
            self._canvas.selection.replace(sizes.resized(size, mark, value), merging="size")
        self.refresh()

    def step(self, by: int) -> None:
        state = self.popover.state
        if state.size is not None:
            self.set_value(state.size.clamp(state.value + by))

    def switch_tool(self, tool: str) -> None:
        """Another shape, or another way of hiding, from inside the pop-up."""
        was_open = self.is_open()
        self._rail.select_tool(tool)
        if was_open:
            self.open()

    def pick_mode(self, mode: str) -> None:
        if mode in spec.HIDES:
            self.switch_tool(mode)
            return
        self.styles.update("text", box=mode == "label")
        self.refresh()

    def pick_fill(self, fill: str) -> None:
        self.styles.update(self._rail.active_tool, fill=fill)
        self.refresh()

    def pick_heads(self, both: bool) -> None:
        self.styles.update("arrow", both_heads=both)
        self.refresh()

    def pick_stamp(self, kind: str) -> None:
        self.styles.update("stamp", stamp=kind)
        setup_desktop.save_last_stamp(kind)
        self.refresh()

    @property
    def is_dashed(self) -> bool:
        return self.styles.of("rect").dash != "solid"

    def toggle_dash(self) -> None:
        dash = "solid" if self.is_dashed else "dashed"
        for shape in spec.SHAPES:
            self.styles.update(shape, dash=dash)
        self.refresh()

    @property
    def is_snapping(self) -> bool:
        return self.styles.of("highlighter").snap == "text"

    def toggle_snap(self) -> None:
        self.styles.update("highlighter", snap="free" if self.is_snapping else "text")

    # -- the buttons ---------------------------------------------------------

    def act(self, action: str) -> None:
        if action == "clear":
            self.close()
            self._rail.clearRequested.emit()
        elif action == "delete":
            self._canvas.selection.delete()
        elif action == "duplicate":
            self._duplicate()

    def _duplicate(self) -> None:
        mark = self._canvas.selected
        if mark is None:
            return
        copy = markedit.moved(mark, _DUPLICATE_STEP)
        self._canvas.store.add(copy)
        self._canvas.selection.select(copy)
        self._canvas.marksChanged.emit()
