"""The annotate rail: one icon-only row beside the selection."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout

from snipux import design
from snipux.i18n import tr
from snipux.marks import ToolStyle
from snipux.rail import RailButton, Separator, style, tip_side
from snipux.toolbar.draggable import DraggableChrome

from .buttons import PrimaryAction, StyleDot, WatermarkButton
from .keys import BLUR_KEY_CODE, TOOL_KEY_CODES, TOOL_KEYS
from .placer import RailPlacer

# The slots in order: a tool, or a family that shows its last used sibling.
_SLOTS = (
    "select", "pen", "highlighter", "shapes", "step", "stamp", "text", "redact", "eraser",
)
# The slots whose click opens a menu as well as arming their tool.
MENU_SLOTS = ("shapes", "stamp", "redact", "eraser")
_ICONS = {"select": "move", "spotlight": "eye"}


def icon_of(tool: str) -> str:
    return _ICONS.get(tool, tool)


def name_of(tool: str) -> str:
    named = {"select": tr("Select and move"), "highlighter": tr("Marker"), "step": tr("Number")}
    return named.get(tool) or design.tokens.TOOL_NAMES[tool]


class AnnotateRail(DraggableChrome):
    """What the overlay puts beside a selection to mark it up.

    A view: it knows which tool is armed and says what was pressed. The
    menus its buttons open, and what everything does, are the overlay's.
    It can be dragged by its own surface (`DraggableChrome`).
    """

    toolSelected = Signal(str)
    # A tool clicked on the rail, ahead of the `toolSelected` it causes.
    toolPicked = Signal(str)
    # "finish", "style" or one of `MENU_SLOTS`: a button with a menu was
    # pressed.
    menuRequested = Signal(str)
    watermarkToggled = Signal()
    watermarkMenuRequested = Signal()
    dropperRequested = Signal()
    hideSensitiveToggled = Signal(bool)
    undoRequested = Signal()
    recordRequested = Signal()
    discardRequested = Signal()
    copyRequested = Signal()
    saveRequested = Signal()
    openRequested = Signal()
    pinRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._placer = RailPlacer()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.tip_side = "above"
        self.redo_enabled = False
        self._active: str | None = None
        self._shown = {family: tools[0] for family, tools in design.tokens.FAMILIES.items()}
        self._row = QHBoxLayout(self)
        pad = style.Metric.BAR_PAD
        self._row.setContentsMargins(pad, pad, pad, pad)
        self._row.setSpacing(style.Metric.GAP)
        self._build_finish()
        self._build_tools()
        self._build_actions()

    # -- construction ------------------------------------------------------

    def _build_finish(self) -> None:
        self._action = PrimaryAction(self)
        self._action.activated.connect(self._on_destination_activated)
        self._action.menuRequested.connect(lambda: self.menuRequested.emit("finish"))
        self._row.addWidget(self._action)
        self._row.addWidget(Separator(self))

    def _build_tools(self) -> None:
        self._tool_buttons: dict[str, RailButton] = {}
        for slot in _SLOTS:
            button = RailButton(menu=slot in MENU_SLOTS, parent=self)
            self._tool_buttons[slot] = button
            self._row.addWidget(button)
            self._show_slot(slot)
            if slot in MENU_SLOTS:
                button.clicked.connect(lambda _=False, s=slot: self.menuRequested.emit(s))
                button.rightClicked.connect(lambda s=slot: self.menuRequested.emit(s))
            else:
                button.clicked.connect(lambda _=False, s=slot: self.pick_slot(s))
        self._style_dot = StyleDot(self)
        self._style_dot.clicked.connect(lambda: self.menuRequested.emit("style"))
        self._row.addWidget(self._style_dot)
        self._row.addWidget(Separator(self))

    def _build_actions(self) -> None:
        self.hide_button = RailButton("hide", parent=self)
        self.hide_button.clicked.connect(
            lambda: self.hideSensitiveToggled.emit(not self.hide_button.is_on)
        )
        self.watermark_button = WatermarkButton(self)
        self.watermark_button.clicked.connect(self.watermarkToggled)
        self.watermark_button.menuRequested.connect(self.watermarkMenuRequested)
        self.undo_button = RailButton("undo", tr("Undo"), "Ctrl Z", parent=self)
        self.undo_button.clicked.connect(self.undoRequested)
        self.undo_button.setEnabled(False)
        self.record_button = RailButton("video", tr("Record this area instead"), "Tab", parent=self)
        self.record_button.clicked.connect(self.recordRequested)
        self.discard_button = RailButton("trash", tr("Discard"), "Esc", parent=self)
        self.discard_button.clicked.connect(self.discardRequested)
        for button in (
            self.hide_button, self.watermark_button, self.undo_button, self.record_button,
            self.discard_button,
        ):
            self._row.addWidget(button)
        self.set_hide_sensitive(False)

    def button(self, name: str) -> RailButton:
        """The button the menu called `name` opens from."""
        if name == "finish":
            return self._action.arrow
        if name == "style":
            return self._style_dot
        return self._tool_buttons[name]

    # -- tools -------------------------------------------------------------

    @property
    def active_tool(self) -> str | None:
        return self._active

    def slot_tool(self, slot: str) -> str:
        """The tool `slot` arms: itself, or its family's last used."""
        return self._shown.get(slot, slot)

    def pick_slot(self, slot: str) -> None:
        tool = self.slot_tool(slot)
        self.toolPicked.emit(tool)
        self.select_tool(tool)

    def select_tool(self, tool: str) -> None:
        """Arm `tool`: a click, a menu pick and a key all arrive here. The
        eyedropper is not armed: it borrows one click and hands back."""
        if tool == "eyedropper":
            self.dropperRequested.emit()
            return
        for family, siblings in design.tokens.FAMILIES.items():
            if tool in siblings:
                self._shown[family] = tool
                self._show_slot(family)
        self._active = tool
        for slot, button in self._tool_buttons.items():
            button.set_on(self.slot_tool(slot) == tool)
        self.toolSelected.emit(tool)

    def _show_slot(self, slot: str) -> None:
        tool = self.slot_tool(slot)
        button = self._tool_buttons[slot]
        button.set_icon(icon_of(tool))
        button.set_tip(name_of(tool), TOOL_KEYS.get(tool, ""))

    def handle_tool_key(self, key: int) -> bool:
        if key == BLUR_KEY_CODE:
            self.select_tool(self._next_blur())
            return True
        tool = TOOL_KEY_CODES.get(key)
        if tool is None:
            return False
        self.select_tool(tool)
        return True

    def _next_blur(self) -> str:
        family = design.tokens.FAMILIES["redact"]
        if self._active not in family:
            return self._shown["redact"]
        return family[(family.index(self._active) + 1) % len(family)]

    # -- what it shows -----------------------------------------------------

    def set_destination(self, destination: str, copies_too: bool = False) -> None:
        self._action.set_destination(destination, copies_too)

    def destination(self) -> str:
        return self._action.destination

    def _on_destination_activated(self, destination: str) -> None:
        {
            "Save": self.saveRequested,
            "Open": self.openRequested,
            "Pin": self.pinRequested,
        }.get(destination, self.copyRequested).emit()

    def set_style_preview(self, tool_style: ToolStyle) -> None:
        self._style_dot.set_style(tool_style)

    def set_style_available(self, available: bool) -> None:
        self._style_dot.setEnabled(available)

    def set_style_open(self, open_: bool) -> None:
        self._style_dot.set_open(open_)

    def set_hide_sensitive(self, on: bool, unavailable: str = "") -> None:
        """`unavailable` is why this computer cannot read the picture."""
        on = on and not unavailable
        self.hide_button.set_on(on)
        self.hide_button.setEnabled(not unavailable)
        tip = tr("Sensitive info hidden") if on else tr("Hide sensitive info")
        self.hide_button.set_tip(unavailable or tip)

    def set_watermark_on(self, on: bool) -> None:
        self.watermark_button.set_on(on)

    def set_watermark_unavailable(self, reason: str) -> None:
        self.watermark_button.set_unavailable_reason(reason)

    def set_undo_enabled(self, enabled: bool) -> None:
        self.undo_button.setEnabled(enabled)

    def set_redo_enabled(self, enabled: bool) -> None:
        """Redo has no button here, only Ctrl Shift Z."""
        self.redo_enabled = enabled

    def set_capture_mode(self, label: str) -> None:
        """The rail shows no capture mode; the top bar does."""

    # -- placing -----------------------------------------------------------

    @property
    def side(self) -> str:
        """Where it sits by its selection: "below", "above" or "inside"."""
        return self._placer.side

    def reposition(
        self, selection: QRect, bounds: QRectF, elsewhere: QRectF | None = None
    ) -> None:
        super().reposition(selection, bounds, elsewhere)
        self.tip_side = tip_side(self.side)

    def _is_grip(self, pos) -> bool:
        child = self.childAt(pos.toPoint())
        return child is None or isinstance(child, Separator)

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour("bar"))
        painter.setPen(QPen(style.colour("ring"), 1))
        radius = style.Metric.BAR_RADIUS
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        painter.end()
