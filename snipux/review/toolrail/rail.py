"""The row of tools at the foot of the picture."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...i18n import tr
from ...popovers.options import panel
from . import spec


class ToolRail(panel.Panel):
    # The tool in hand is now this one.
    toolSelected = Signal(str)
    # A tool was asked for: by a click on its button, or else by its key.
    toolRequested = Signal(str, bool)
    undoRequested = Signal()
    redoRequested = Signal()
    clearRequested = Signal()
    cropRequested = Signal()
    moreRequested = Signal()

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._tool: str | None = None
        # The last of each group in hand, which its button shows and arms.
        self._last = {slot: tools[0] for slot, tools in spec.GROUPS.items()}
        self._last["extra"] = spec.EXTRAS[0]
        # What there is to redo: the ⋯ menu's to show.
        self.can_redo = False
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(2)
        row.setSizeConstraint(QHBoxLayout.SizeConstraint.SetFixedSize)
        self.buttons: dict[str, panel.IconButton] = {}
        self._build_tools(row)
        self._build_actions(row)

    def _build_tools(self, row: QHBoxLayout) -> None:
        for slot in (*spec.SLOTS, "extra"):
            button = panel.IconButton(spec.icon_of(self._last.get(slot, slot)), "")
            button.clicked.connect(lambda _=False, s=slot: self._click(s))
            self.buttons[slot] = button
            self._name(slot)
            row.addWidget(button)
        self.buttons["extra"].hide()

    def _build_actions(self, row: QHBoxLayout) -> None:
        self._divide(row)
        self.eyedropper_button = panel.IconButton(
            "eyedropper", tr("Pick a colour from the picture") + "  I"
        )
        self.eyedropper_button.clicked.connect(
            lambda: self.toolRequested.emit(spec.EYEDROPPER, True)
        )
        row.addWidget(self.eyedropper_button)
        self._divide(row)
        self.undo_button = panel.IconButton("undo", tr("Undo") + "  Ctrl+Z")
        self.undo_button.clicked.connect(self.undoRequested)
        self.undo_button.setEnabled(False)
        row.addWidget(self.undo_button)
        self.more_button = panel.IconButton("more", tr("More: crop, spotlight, redo"))
        self.more_button.on_colour, self.more_button.on_background = panel.TEXT, panel.PRESSED_CSS
        self.more_button.clicked.connect(self.moreRequested)
        row.addWidget(self.more_button)

    def _divide(self, row: QHBoxLayout) -> None:
        line = QWidget()
        line.setFixedSize(1, 18)
        line.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        line.setStyleSheet("background: rgba(255, 255, 255, 0.09);")
        row.addSpacing(4)
        row.addWidget(line)
        row.addSpacing(4)

    def _name(self, slot: str) -> None:
        tool = self._last.get(slot, slot)
        key = spec.KEYS.get("hide" if slot == "hide" else tool, "")
        name = spec.NAMES.get("hide" if slot == "hide" else tool, tool)
        text = f"{name}  {key}" if key else name
        self.buttons[slot].setToolTip(text)
        self.buttons[slot].setAccessibleName(text)

    # -- the tool in hand ----------------------------------------------------

    @property
    def active_tool(self) -> str | None:
        return self._tool

    def tool_of_slot(self, slot: str) -> str:
        return self._last.get(slot, slot)

    def _click(self, slot: str) -> None:
        self.toolRequested.emit(self.tool_of_slot(slot), True)

    def select_tool(self, tool: str) -> None:
        self._tool = tool
        slot = spec.slot_of(tool)
        if slot in self._last:
            self._last[slot] = tool
            if slot != "hide":
                self.buttons[slot].set_icon(spec.icon_of(tool))
            self._name(slot)
        self.buttons["extra"].setVisible(slot == "extra")
        for name, button in self.buttons.items():
            button.set_on(name == slot)
        self.eyedropper_button.set_on(tool == spec.EYEDROPPER)
        self.toolSelected.emit(tool)

    def handle_tool_key(self, key: int) -> bool:
        if key == spec.CROP_KEY:
            self.cropRequested.emit()
            return True
        tool = spec.KEY_CODES.get(key)
        if tool is None:
            return False
        self.toolRequested.emit(self.tool_of_slot(tool), False)
        return True

    # -- history ---------------------------------------------------------------

    def set_undo_enabled(self, enabled: bool) -> None:
        self.undo_button.setEnabled(enabled)

    def set_redo_enabled(self, enabled: bool) -> None:
        self.can_redo = enabled

    def button_rect(self, tool: str, host: QWidget) -> QRect:
        """The button lit for `tool`, in `host`'s coordinates."""
        button = self.buttons.get(spec.slot_of(tool), self.eyedropper_button)
        return QRect(button.mapTo(host, QPoint(0, 0)), button.size())
