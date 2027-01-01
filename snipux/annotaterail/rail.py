"""The annotate rail: one icon-only row beside the selection."""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout

from snipux import design
from snipux.i18n import tr
from snipux.rail import Grip, RailButton, shadow, style, tip_side
from snipux.rail.pill import Pill
from snipux.toolbar.draggable import DraggableChrome

from .buttons import PrimaryAction
from .keys import BLUR_KEY_CODE, SHIFT_KEY_CODES, TOOL_KEY_CODES, TOOL_KEYS
from .placer import RailPlacer
from .tools import FAMILY_ORDER, SLOTS, icon_of, name_of


class Extras:
    """What the "…" menu shows as switched on, or greyed with the reason."""

    hide_sensitive = False
    hide_sensitive_unavailable = ""
    watermark = False
    watermark_unavailable = ""


class AnnotateRail(DraggableChrome):
    """What the overlay puts beside a selection to mark it up.

    A view: it knows which tool is armed and says what was pressed. The
    menus its buttons open, and what everything does, are the overlay's.
    It can be dragged by its grip and its own surface (`DraggableChrome`).
    """

    toolSelected = Signal(str)
    # A tool clicked on the rail, ahead of the `toolSelected` it causes.
    toolPicked = Signal(str)
    # "finish" or "more": a button with a menu was pressed.
    menuRequested = Signal(str)
    watermarkToggled = Signal()
    watermarkMenuRequested = Signal()
    dropperRequested = Signal()
    hideSensitiveToggled = Signal(bool)
    undoRequested = Signal()
    copyRequested = Signal()
    saveRequested = Signal()
    openRequested = Signal()
    pinRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._placer = RailPlacer()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.tip_side = "below"
        self.redo_enabled = False
        self.extras = Extras()
        self._active: str | None = None
        self._shown = {slot: tools[0] for slot, tools in FAMILY_ORDER.items()}
        self._stamp_kind = design.tokens.STAMP_DEFAULT
        self._pen_kind = "pen"
        # Glides from tool to tool, behind them.
        self._pill = Pill(self, style.Metric.BUTTON_RADIUS)
        self._row = QHBoxLayout(self)
        pad = style.Metric.BAR_PAD
        self._row.setContentsMargins(pad, pad, pad, pad)
        self._row.setSpacing(style.Metric.GAP)
        self.grip = Grip(self)
        self._row.addWidget(self.grip)
        self._build_tools()
        self._build_actions()
        shadow.cast(self, style.Metric.BAR_RADIUS)

    # -- construction ------------------------------------------------------

    def _build_tools(self) -> None:
        self._tool_buttons: dict[str, RailButton] = {}
        for slot in SLOTS:
            button = RailButton(parent=self)
            button.glides = True
            self._tool_buttons[slot] = button
            self._row.addWidget(button)
            self._show_slot(slot)
            # A family's other tools are in the drawer, not a menu.
            button.clicked.connect(lambda _=False, s=slot: self.pick_slot(s))

    def _build_actions(self) -> None:
        self._row.addSpacing(style.Metric.GROUP_GAP)
        self.dropper_button = RailButton(
            "eyedropper", tr("Pick from screenshot"), "I", parent=self
        )
        self.dropper_button.clicked.connect(self.dropperRequested)
        self._row.addWidget(self.dropper_button)
        self._row.addSpacing(style.Metric.GROUP_GAP)
        self.undo_button = RailButton("undo", tr("Undo"), "Ctrl Z", parent=self)
        self.undo_button.clicked.connect(self.undoRequested)
        self.undo_button.setEnabled(False)
        self._row.addWidget(self.undo_button)
        self.more_button = RailButton("more", tr("More"), parent=self)
        self.more_button.clicked.connect(lambda: self.menuRequested.emit("more"))
        self._row.addWidget(self.more_button)
        self._row.addSpacing(style.Metric.GROUP_GAP + 2)
        self._action = PrimaryAction(self)
        self._action.activated.connect(self._on_destination_activated)
        self._action.menuRequested.connect(lambda: self.menuRequested.emit("finish"))
        self._row.addWidget(self._action)

    def button(self, name: str) -> RailButton:
        """The button the menu called `name` opens from."""
        named = {
            "finish": self._action.arrow,
            "more": self.more_button,
        }
        if name in named:
            return named[name]
        return self._tool_buttons["markers" if name == "stamp" else name]

    # -- tools -------------------------------------------------------------

    @property
    def active_tool(self) -> str | None:
        return self._active

    def slot_tool(self, slot: str) -> str:
        """The tool `slot` arms: itself, or its family's last used."""
        return self._shown.get(slot, slot)

    def button_for_tool(self, tool: str | None) -> RailButton | None:
        """The button that arms `tool` as things stand, if one does."""
        for slot, button in self._tool_buttons.items():
            if self.slot_tool(slot) == tool:
                return button
        return None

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
        for slot, tools in FAMILY_ORDER.items():
            if tool in tools:
                self._shown[slot] = tool
                self._show_slot(slot)
        self._active = tool
        for slot, button in self._tool_buttons.items():
            button.set_on(self.slot_tool(slot) == tool)
        self._light_tool()
        self.toolSelected.emit(tool)

    def _light_tool(self, *, glide: bool = True) -> None:
        button = self.button_for_tool(self._active)
        rect = None if button is None else QRectF(button.geometry())
        self._pill.move_to(rect, glide=glide)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._light_tool(glide=False)

    def set_dropper_on(self, on: bool) -> None:
        self.dropper_button.set_on(on)

    def set_stamp_kind(self, kind: str) -> None:
        """The stamp the stamp tool puts down, which the Markers button shows."""
        self._stamp_kind = kind
        self._show_slot("markers")

    def set_pen_kind(self, kind: str) -> None:
        """Pen, pencil or marker, which the pen's button shows."""
        self._pen_kind = kind
        self._show_slot("pen")

    def _show_slot(self, slot: str) -> None:
        tool = self.slot_tool(slot)
        button = self._tool_buttons[slot]
        icon = self._pen_kind if tool == "pen" else icon_of(tool, self._stamp_kind)
        button.set_icon(icon)
        button.set_tip(name_of(tool), TOOL_KEYS.get(tool, ""))

    def handle_tool_key(self, key: int, shift: bool = False) -> bool:
        if key == BLUR_KEY_CODE:
            self.select_tool(self._next_blur())
            return True
        tool = (SHIFT_KEY_CODES.get(key) if shift else None) or TOOL_KEY_CODES.get(key)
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

    def set_hide_sensitive(self, on: bool, unavailable: str = "") -> None:
        """`unavailable` is why this computer cannot read the picture."""
        self.extras.hide_sensitive = on and not unavailable
        self.extras.hide_sensitive_unavailable = unavailable

    def set_watermark_on(self, on: bool) -> None:
        self.extras.watermark = on

    def set_watermark_unavailable(self, reason: str) -> None:
        self.extras.watermark_unavailable = reason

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
        return child is None or child is self.grip

    def mouseDoubleClickEvent(self, event) -> None:
        event.accept()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(style.colour("bar"))
        painter.setPen(QPen(style.colour("ring"), 1))
        radius = style.Metric.BAR_RADIUS
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
        self._pill.paint(painter)
        painter.end()
