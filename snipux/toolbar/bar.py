"""The stills bar itself: what is on it, and what a press on each part reports."""

from __future__ import annotations

from PyQt6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QHBoxLayout, QWidget

from snipux import design, glass
from snipux.marks import ToolStyle

from .buttons import _Divider, _IconButton, _PillButton
from .draggable import DraggableChrome
from .pills import capture_chip, done_button
from .splitaction import _SplitAction
from .styledot import _StyleDot
from .tools import REDACTION_KEY_CODE, SELECT_KEY_CODE, SHORTCUT_KEY_CODES
from .toolslots import ToolSlots
from .watermarkslot import _WatermarkSlot

_DESTINATION_ICONS = {"Copy": "copy", "Save": "save", "Open": "eye", "Pin": "pin"}


class FloatingBar(DraggableChrome):
    """The stills bar: one row under the selection, per
    docs/design/bars/README.md section 2 -- the destination at the left end,
    eight tool slots in a fixed order of consequence, the style dot and the
    watermark, then undo and clear.

    Two of the slots hold families (`tokens.FAMILIES`): shapes and
    redaction. A family slot shows whichever sibling was used last, a notch
    in its corner asks for the family's menu, and each sibling keeps its own
    shortcut. The menu itself is the hosting window's, as is the popover the
    style dot opens: they are chrome over that window, not part of this row
    (see `FamilyMenu`).

    A real child widget of the window it sits over, built from real buttons
    -- never painted inside that window's paintEvent -- which is what gives
    every control a tooltip and hover state for free. `paintEvent` paints the
    glass -- the frame behind the bar blurred, under a translucent fill
    (`snipux.glass`) -- as a *brush*, not a reduced-*opacity* widget:
    `setWindowOpacity` would dim every glyph along with the background.
    """

    toolSelected = pyqtSignal(str)
    # A tool picked with the pointer on this row, emitted just before the
    # `toolSelected` it causes. Clicking a tool closes whatever menu is open;
    # a key that changes the tool does not have to, and only this tells the
    # two apart.
    toolPicked = pyqtSignal(str)
    # "shapes" or "redact": the notch was pressed, or the slot right-clicked.
    familyMenuRequested = pyqtSignal(str)
    styleRequested = pyqtSignal()
    # The watermark slot pressed, or its notch -- only while there is a mark
    # to stamp. Whether the watermark is on is the hosting window's to say.
    watermarkToggled = pyqtSignal()
    watermarkMenuRequested = pyqtSignal()
    undoRequested = pyqtSignal()
    redoRequested = pyqtSignal()
    clearRequested = pyqtSignal()
    copyRequested = pyqtSignal()
    saveRequested = pyqtSignal()
    openRequested = pyqtSignal()
    # SNX-83: the destination menu's fourth ending, alongside the three
    # above -- see `OverlayWindow._open_destination_menu`.
    pinRequested = pyqtSignal()
    destinationMenuRequested = pyqtSignal()
    captureChipClicked = pyqtSignal()
    # Which tool the cursor is over, so a window can name it without relying
    # on Qt's tooltip timer -- see `ToolHintStrip`.
    toolHovered = pyqtSignal(str)
    toolUnhovered = pyqtSignal()
    # The same for a control that is not a tool: what it says about itself.
    # Leaving one is `toolUnhovered` too.
    controlHovered = pyqtSignal(str)

    UNDO_SHORTCUT = "Ctrl+Z"
    REDO_SHORTCUT = "Ctrl+Shift+Z"

    def __init__(self, parent=None, *, capture_chip: bool = True, trailing: str = "save"):
        """`capture_chip` and `trailing` exist for the review window, which
        instantiates this very widget rather than growing a second one --
        see `docs/design/handoff-windows.md`, "Annotate mode".

        There is nothing left to capture in that window, so its bar has no
        capture-mode chip; and its footer already owns Copy and Save As, so
        its trailing action is `Done` instead. Those are the only two
        differences the design allows, which is why they are the only two
        parameters.

        The watermark slot goes with `Done`. The snip a review window opens
        is one the overlay has already exported, stamped with the watermark
        if it was on, so a slot there could only stamp it a second time.
        """
        super().__init__(parent)
        self._trailing = trailing
        # The widget's own backdrop is transparent so paintEvent's alpha
        # fill is the only thing establishing a background colour --
        # without this attribute Qt composites the widget as opaque and the
        # "94% alpha, not 94% opacity" distinction has nothing to paint
        # against.
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        metric = design.tokens.BarMetric
        layout = QHBoxLayout(self)
        inset = metric.PAD + metric.BORDER
        layout.setContentsMargins(inset, inset, inset, inset)
        layout.setSpacing(metric.GAP)
        self._build_primary_action(layout)
        self._build_capture_chip(layout, shown=capture_chip and trailing == "done")
        self._build_tool_slots(layout)
        self._build_style_slots(layout)
        self._build_history_buttons(layout)
        self._describe_controls()

    # -- construction ----------------------------------------------------

    def _build_primary_action(self, layout: QHBoxLayout) -> None:
        """The primary action, at the LEFT end and before a divider: picking a
        tool never changes anything to its left. It used to trail the bar, so
        the one control that finishes the snip was the last thing read and
        moved every time the tool group changed width.

        The overlay leads with a split button -- "the chooser sets the split
        button's face; the chevron always offers the other two" -- so the
        destination chosen before the snip is already under the cursor. The
        review window keeps its pair: its footer already owns the exports, and
        a second destination control on the bar above them would be two
        answers to one question.
        """
        self._action: _SplitAction | None = None
        self._copy_button: _IconButton | None = None
        self._save_button: _PillButton | None = None
        if self._trailing == "done":
            self._copy_button = _IconButton(
                "copy", "Copy", idle_color=design.color("ICON_NEUTRAL")
            )
            self._copy_button.clicked.connect(self.copyRequested)
            layout.addWidget(self._copy_button)

            self._save_button = done_button()
            self._save_button.clicked.connect(self.saveRequested)
            layout.addWidget(self._save_button)
        else:
            self._action = _SplitAction(self)
            self._action.activated.connect(self._on_destination_activated)
            self._action.menuRequested.connect(self.destinationMenuRequested)
            layout.addWidget(self._action)
        self._add_divider(layout)

    def _build_capture_chip(self, layout: QHBoxLayout, *, shown: bool) -> None:
        """The chip is built but not placed on the overlay's bar: the
        handoff's post-selection bar carries no mode control, and the way
        back to one is Space, which reopens the chooser with the mode still
        on it.
        """
        self._chip = capture_chip()
        self._chip.clicked.connect(self.captureChipClicked)
        if shown:
            layout.addWidget(self._chip)
            self._add_divider(layout)
        else:
            self._chip.hide()

    def _build_tool_slots(self, layout: QHBoxLayout) -> None:
        names = list(design.tokens.STILLS_SLOTS)
        if self._trailing == "done":
            names.insert(0, design.tokens.SELECT_TOOL)
        self._slots = ToolSlots(names, self)
        self._slots.picked.connect(self._on_tool_picked)
        self._slots.familyMenuRequested.connect(self.familyMenuRequested)
        self._slots.hovered.connect(self.toolHovered)
        self._slots.unhovered.connect(self.toolUnhovered)
        self._tool_buttons = self._slots.buttons
        for button in self._tool_buttons.values():
            layout.addWidget(button)
        self._add_divider(layout)

    def _build_style_slots(self, layout: QHBoxLayout) -> None:
        """The style dot and the watermark, in one group where the handoff
        puts them: the two slots that set how the snip looks, rather than
        what is drawn on it. The window the bar sits over decides what a
        press means.
        """
        self._style_dot = _StyleDot(self)
        self._style_dot.clicked.connect(self.styleRequested)
        layout.addWidget(self._style_dot)

        self._watermark = _WatermarkSlot(self)
        self._watermark.clicked.connect(self._on_watermark_pressed)
        self._watermark.notch.clicked.connect(self._on_watermark_menu_pressed)
        self._watermark.rightClicked.connect(self._on_watermark_menu_pressed)
        if self._trailing == "done":
            self._watermark.hide()
        else:
            layout.addWidget(self._watermark)
        self._add_divider(layout)

    def _build_history_buttons(self, layout: QHBoxLayout) -> None:
        """Undo and clear only, per the handoff's bar. Redo keeps its
        keyboard shortcut and its place in the review window; on the overlay
        it was a button pressed far less often than the tools it was widening
        the bar for.
        """
        self._undo_button = _IconButton("undo", f"Undo — {self.UNDO_SHORTCUT}")
        self._undo_button.clicked.connect(self.undoRequested)
        self._undo_button.setEnabled(False)
        layout.addWidget(self._undo_button)

        self._redo_button = _IconButton("redo", f"Redo — {self.REDO_SHORTCUT}")
        self._redo_button.clicked.connect(self.redoRequested)
        self._redo_button.setEnabled(False)
        if self._trailing == "done":
            layout.addWidget(self._redo_button)
        else:
            self._redo_button.hide()

        self._clear_button = _IconButton(
            "trash",
            "Clear ink",
            hover_bg=design.bar_color("DANGER_BG"),
            hover_color=design.bar_color("DANGER_FG"),
        )
        self._clear_button.clicked.connect(self.clearRequested)
        layout.addWidget(self._clear_button)

    def _add_divider(self, layout: QHBoxLayout) -> None:
        metric = design.tokens.BarMetric
        layout.addSpacing(metric.DIVIDER_MARGIN)
        layout.addWidget(
            _Divider(self, height=metric.DIVIDER_H, colour=design.bar_color("DIVIDER"))
        )
        layout.addSpacing(metric.DIVIDER_MARGIN)

    def _describe_controls(self) -> None:
        """Set out the controls the strip describes by their own words; a
        tool slot reports its tool instead, through `toolHovered`."""
        self._described = [
            widget
            for widget in (
                self._copy_button, self._save_button, self._chip, self._style_dot,
                self._watermark, self._undo_button, self._redo_button, self._clear_button,
            )
            if widget is not None
        ]
        for child in self.findChildren(QWidget):
            child.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        """One description at a time: the strip under the bar gives it, so
        Qt's own tooltip never opens over this row.

        The strip was added because Qt's tooltips did not reliably appear on
        an always-on-top frameless window. On Windows they do, and every
        hover showed both. The text stays set on each control: it is what
        the strip shows and what a screen reader is given.
        """
        kind = event.type()
        if kind == QEvent.Type.ToolTip:
            event.accept()
            return True
        if watched in getattr(self, "_described", ()):
            if kind == QEvent.Type.Enter or (
                # A press can change what the control says -- the watermark
                # switching on -- with the pointer still on it.
                kind == QEvent.Type.ToolTipChange and watched.underMouse()
            ):
                self.controlHovered.emit(watched.toolTip())
            elif kind == QEvent.Type.Leave:
                self.toolUnhovered.emit()
        return super().eventFilter(watched, event)

    # -- destination -----------------------------------------------------

    def set_destination(self, destination: str) -> None:
        """Put `destination` on the split button's face.

        A no-op on the review window's bar, which has no split button --
        its footer owns the exports.
        """
        if self._action is None:
            return
        self._action.set_destination(
            destination, _DESTINATION_ICONS.get(destination, "copy")
        )

    def destination(self) -> str:
        return self._action.destination() if self._action is not None else "Copy"

    def _on_destination_activated(self, destination: str) -> None:
        {
            "Copy": self.copyRequested,
            "Save": self.saveRequested,
            "Open": self.openRequested,
            "Pin": self.pinRequested,
        }.get(destination, self.copyRequested).emit()

    # -- capture mode ----------------------------------------------------

    def set_capture_mode(self, label: str) -> None:
        """Update the chip's own label to `label`, and re-centre the bar for
        its new width.

        SNX-68: `_PillButton.sizeHint` (SNX-59) already measures the new
        label correctly, but nothing re-read it after construction, so the
        bar itself stayed at its old width and clipped whichever label
        didn't fit in it. Replaying the last `reposition` call redoes both
        the sizing *and* the centring in one place. Falls back to a plain
        resize when `reposition` was never called at all -- a bare
        `FloatingBar()` with no selection yet.
        """
        self._chip.set_text(label)
        if not self.place_again():
            self.resize(self.sizeHint())

    # -- tools -----------------------------------------------------------

    def _on_tool_picked(self, tool: str) -> None:
        self.toolPicked.emit(tool)
        self.select_tool(tool)

    def select_tool(self, tool: str) -> None:
        """Make `tool` the active tool, the one place that happens -- a
        click, a family menu pick and a shortcut key all arrive here, so
        none of them is a copy of the others that could drift.
        """
        self._slots.show_sibling(tool)
        self.set_active_tool(tool)
        self.toolSelected.emit(tool)

    def handle_tool_key(self, key: int) -> bool:
        """Arm whatever `key` reaches, as `select_tool` would, and say
        whether it was a tool key at all. The redaction family's one key
        cycles its siblings.
        """
        tool = SHORTCUT_KEY_CODES.get(key)
        if tool is not None:
            self.select_tool(tool)
            return True
        if key == SELECT_KEY_CODE and design.tokens.SELECT_TOOL in self._tool_buttons:
            self.select_tool(design.tokens.SELECT_TOOL)
            return True
        if key == REDACTION_KEY_CODE:
            self.cycle_redaction()
            return True
        return False

    def cycle_redaction(self) -> None:
        """The redaction key: arm the sibling the slot shows, or, when a
        redaction tool is already armed, the next one after it.
        """
        self.select_tool(self._slots.next_redaction())

    def family_choice(self, family: str) -> str:
        """The sibling `family`'s slot shows."""
        return self._slots.family_choice(family)

    def set_active_tool(self, tool: str | None) -> None:
        """Mark `tool`'s slot active and every other slot idle."""
        self._slots.set_active(tool)
        # Select draws nothing: the dot is for whatever is selected with it.
        self._style_dot.set_tool(None if tool == design.tokens.SELECT_TOOL else tool)

    @property
    def active_tool(self) -> str | None:
        return self._slots.active_tool

    def slot_rect(self, slot: str, host: QWidget) -> QRect:
        """`slot`'s button, in `host`'s coordinates -- where a menu for it is
        anchored.
        """
        button = self._tool_buttons[slot]
        return QRect(button.mapTo(host, QPoint(0, 0)), button.size())

    # -- style -----------------------------------------------------------

    def set_style_preview(self, style: ToolStyle) -> None:
        """What the style dot shows: the active tool's style."""
        self._style_dot.set_style(style)

    def set_style_tool(self, tool: str | None) -> None:
        """What the style dot styles, where that is not the active tool: the
        mark that is selected, or None for nothing."""
        self._style_dot.set_tool(tool)

    def set_style_open(self, open_: bool) -> None:
        self._style_dot.set_open(open_)

    def style_dot_rect(self, host: QWidget) -> QRect:
        """The style dot, in `host`'s coordinates -- where its popover is
        anchored.
        """
        return QRect(self._style_dot.mapTo(host, QPoint(0, 0)), self._style_dot.size())

    # -- watermark -------------------------------------------------------

    def set_watermark_on(self, on: bool) -> None:
        self._watermark.set_on(on)

    def set_watermark_unavailable(self, reason: str) -> None:
        """Grey the watermark slot with `reason` for why, or pass "" when
        there is a mark to stamp."""
        self._watermark.set_unavailable_reason(reason)

    def watermark_rect(self, host: QWidget) -> QRect:
        """The watermark slot, in `host`'s coordinates -- where its menu is
        anchored."""
        return QRect(self._watermark.mapTo(host, QPoint(0, 0)), self._watermark.size())

    def _on_watermark_pressed(self) -> None:
        if not self._watermark.unavailable_reason:
            self.watermarkToggled.emit()

    def _on_watermark_menu_pressed(self) -> None:
        if not self._watermark.unavailable_reason:
            self.watermarkMenuRequested.emit()

    # -- undo / redo -----------------------------------------------------

    def set_undo_enabled(self, enabled: bool) -> None:
        self._undo_button.setEnabled(enabled)

    def set_redo_enabled(self, enabled: bool) -> None:
        self._redo_button.setEnabled(enabled)

    # -- fill ------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        metric = design.tokens.BarMetric
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = glass.rounded(rect, metric.RADIUS)

        # design.bar_color("BAR_BG") already carries its 94% alpha --
        # painted here as a translucent *fill* over the blurred frame, never
        # as reduced *widget* opacity, so every child painted after this
        # stays fully opaque.
        self.glass.paint(painter, path, design.bar_color("BAR_BG"))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(design.bar_color("BAR_BORDER"))
        painter.drawPath(path)
        painter.end()
