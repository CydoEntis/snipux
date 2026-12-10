"""The style popover.

docs/design/bars/README.md, "Style dot + popover" and "11a is conditional on
the keyboard", is the authority, and docs/design/bars/divergences.md overrides
it wherever the two differ. One 216px popover over the style dot replaces the
colour-and-stroke tray and the blur tray that used to hang under the bar. It
renders only the sections the active tool can use (`tokens.STYLE_SECTIONS`),
and every change goes into that tool's own style (`marks.ToolStyles`).

Nothing in it takes the keyboard focus -- a focused slider swallows every
style key (`OverlayWindow._shortcuts_suppressed`) -- and it is a child of the
window the bar sits over rather than a popup, for the reasons `FamilyMenu`
gives.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QVBoxLayout, QWidget

from snipux import design
from snipux.i18n import tr
from snipux.marks import ToolStyle, ToolStyles
from snipux.toolbar import BarChrome

from .cycles import _CycleButton
from .cyclesteps import cycle_of, cycle_step, cycle_tooltip
from .sliders import style_readout, style_slider
from .stylekeys import STEP_KEY_CODES, LINE_STYLE_KEY_CODE, STEP_KEYS, SWATCH_KEY_CODES
from .surface import menu_geometry, paint_menu
from .swatches import _CustomColorButton, _SwatchButton


class StylePopover(BarChrome):
    """The style dot's popover: the active tool's style, and only the parts
    of it that tool can use.

    Two rows at most. The seven swatches and `+`, across one row; then fill
    and line, each one click-through button, and a strength or a stroke
    slider with its readout. A section the tool cannot use is hidden, never
    shown and inert.

    It is also where a tool's style changes from the keyboard, open or
    closed (`handle_key`), so a key and a click can never disagree about
    what they did. Every change goes into the `marks.ToolStyles` it was
    given, and `styleChanged` names the tool it changed.
    """

    styleChanged = Signal(str)
    # Shown or hidden -- the style dot reads as pressed while it is open.
    openChanged = Signal(bool)

    SECTIONS = ("color", "fill", "dash", "snap", "strength", "size")

    def __init__(self, styles: ToolStyles, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._styles = styles
        self._tool: str | None = None

        metric = design.tokens.BarMetric
        # Border-box, as the handoff insists: the width is the popover's
        # whole outside edge, padding and border included.
        self.setFixedWidth(metric.MENU_W_STYLE)
        layout = QVBoxLayout(self)
        inset_h = metric.STYLE_PAD_H + metric.BORDER
        inset_v = metric.STYLE_PAD_V + metric.BORDER
        layout.setContentsMargins(inset_h, inset_v, inset_h, inset_v)
        layout.setSpacing(metric.STYLE_ROW_GAP)
        self._layout = layout

        layout.addWidget(self._build_colour_row())
        layout.addWidget(self._build_controls_row())
        self._section_widgets = {
            "color": (self._colour_row,),
            "fill": (self._fill_button,),
            "dash": (self._dash_button,),
            "snap": (self._snap_button,),
            "strength": (self._strength_slider, self._strength_readout),
            "size": (self._size_slider, self._size_readout),
        }
        self.refresh()

    def _build_colour_row(self) -> QWidget:
        self._colour_row = QWidget(self)
        colours = QHBoxLayout(self._colour_row)
        colours.setContentsMargins(0, 0, 0, 0)
        colours.setSpacing(design.tokens.BarMetric.SWATCH_GAP)
        self._swatch_buttons: dict[str, _SwatchButton] = {}
        # SETTINGS_SWATCHES, so the yellow tools start with has one to ring.
        for index, (name, hex_colour) in enumerate(design.tokens.SETTINGS_SWATCHES):
            button = _SwatchButton(name, hex_colour, str(index + 1), self._colour_row)
            button.clicked.connect(lambda checked=False, c=hex_colour: self._apply(colour=c))
            self._swatch_buttons[hex_colour] = button
            colours.addWidget(button)
        self._custom_button = _CustomColorButton(self._colour_row)
        self._custom_button.clicked.connect(self._pick_custom_colour)
        colours.addWidget(self._custom_button)
        return self._colour_row

    def _build_controls_row(self) -> QWidget:
        tokens = design.tokens
        metric = tokens.BarMetric
        self._controls_row = row = QWidget(self)
        controls = QHBoxLayout(row)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(metric.STYLE_CONTROL_GAP)
        self._fill_button = self._build_cycle_button("fill")
        self._dash_button = self._build_cycle_button("dash")
        self._snap_button = self._build_cycle_button("snap")
        self._strength_slider = style_slider(tokens.STRENGTH_RANGE, row)
        self._strength_slider.setToolTip(tr("Redaction strength — {keys}", keys=STEP_KEYS))
        self._strength_slider.valueChanged.connect(lambda value: self._apply(strength=value))
        self._strength_readout = style_readout(metric.READOUT_W_STRENGTH, row)
        self._size_slider = style_slider(tokens.STROKE_RANGE, row)
        self._size_slider.valueChanged.connect(lambda value: self._apply(size=value))
        self._size_readout = style_readout(metric.READOUT_W_SIZE, row)
        for widget in (
            self._fill_button,
            self._dash_button,
            self._snap_button,
            self._strength_slider,
            self._strength_readout,
            self._size_slider,
            self._size_readout,
        ):
            controls.addWidget(widget)
        return row

    def _build_cycle_button(self, kind: str) -> _CycleButton:
        button = _CycleButton(kind, self._controls_row)
        button.clicked.connect(lambda: self._cycle(kind))
        return button

    @property
    def tool(self) -> str | None:
        return self._tool

    def set_tool(self, tool: str | None) -> None:
        """Style `tool` from here on: its sections, holding its style."""
        self._tool = tool
        self.refresh()

    def set_styles(self, styles: ToolStyles, tool: str | None) -> None:
        """Style `tool` out of `styles` from here on: the session's for a
        tool, or a mark's own for a mark that is selected."""
        self._styles = styles
        self.set_tool(tool)

    def sections(self) -> list[str]:
        """The sections showing, in the order they are laid out."""
        return [
            name for name in self.SECTIONS if not self._section_widgets[name][0].isHidden()
        ]

    def setVisible(self, visible: bool) -> None:
        # Every way a popover opens or closes -- the dot, Esc, a press on the
        # frame, the window hiding -- ends here, so the dot cannot be left
        # looking pressed over a popover that is gone.
        was_hidden = self.isHidden()
        super().setVisible(visible)
        if self.isHidden() != was_hidden:
            self.openChanged.emit(not self.isHidden())

    def refresh(self) -> None:
        """Show the tool's sections and nothing else, each holding what the
        tool's style is now.
        """
        wanted = design.tokens.STYLE_SECTIONS.get(self._tool, [])
        for name, widgets in self._section_widgets.items():
            for widget in widgets:
                widget.setHidden(name not in wanted)
        self._controls_row.setHidden(not any(name in wanted for name in self.SECTIONS[1:]))
        self._show_style(self._styles.of(self._tool))
        self._fit_height()

    def _show_style(self, style: ToolStyle) -> None:
        for hex_colour, button in self._swatch_buttons.items():
            button.set_selected(hex_colour.lower() == style.colour.lower())
        self._fill_button.set_state(style.fill, cycle_tooltip("fill", style.fill))
        self._dash_button.set_state(style.dash, cycle_tooltip("dash", style.dash))
        self._snap_button.set_state(style.snap, cycle_tooltip("snap", style.snap))
        for slider, value in (
            (self._strength_slider, style.strength),
            (self._size_slider, style.size),
        ):
            # Quietly: this is the popover catching up with the style, not
            # the user moving the slider.
            blocked = slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(blocked)
        self._strength_readout.setText(str(style.strength))
        self._size_readout.setText(f"{style.size}px")
        size_name = tr("Text size") if self._tool == "text" else tr("Stroke")
        self._size_slider.setToolTip(f"{size_name} — {STEP_KEYS}")

    def _fit_height(self) -> None:
        """Take the height this tool's sections need, now.

        Hiding a row, or a control inside one, changes the popover's height,
        and Qt only settles a layout around a child shown or hidden when it
        next gets round to it -- invalidating is not enough, the cached sizes
        are still the last tool's. Activated inside out here, so the height
        below is this tool's: the first open after switching from the pen to
        a rectangle came up sized for the pen, with the fill and line buttons
        cut off at the bottom.
        """
        for row in (self._colour_row, self._controls_row):
            row.layout().activate()
        self._layout.activate()
        self.resize(self.width(), self.sizeHint().height())

    def _apply(self, **changes) -> None:
        if self._tool is None:
            return
        self._styles.update(self._tool, **changes)
        self.refresh()
        self.styleChanged.emit(self._tool)

    def _cycle(self, kind: str) -> None:
        _now, then = cycle_step(cycle_of(kind), getattr(self._styles.of(self._tool), kind))
        self._apply(**{kind: then[0]})

    def _pick_custom_colour(self) -> None:
        # QColorDialog.getColor() returns an invalid QColor on Cancel rather
        # than raising or returning None, so isValid() is the "did the user
        # choose something" check.
        colour = QColorDialog.getColor(
            QColor(self._styles.of(self._tool).colour), self, tr("Custom colour")
        )
        if colour.isValid():
            self._apply(colour=colour.name())

    def handle_key(self, key: int) -> bool:
        """Apply a style key to the tool, and say whether it did anything.

        1-8 pick a swatch, [ and ] step the stroke -- or a redaction's
        strength, the one slider it has -- and D cycles the line style. A
        key the tool has no section for does nothing, and is left for
        whatever else wants it.
        """
        sections = design.tokens.STYLE_SECTIONS.get(self._tool, [])
        if key in SWATCH_KEY_CODES:
            if "color" not in sections:
                return False
            _name, hex_colour = design.tokens.SETTINGS_SWATCHES[SWATCH_KEY_CODES[key]]
            self._apply(colour=hex_colour)
            return True
        if key in STEP_KEY_CODES:
            step = STEP_KEY_CODES[key]
            style = self._styles.of(self._tool)
            if "size" in sections:
                self._apply(size=style.size + step)
            elif "strength" in sections:
                self._apply(strength=style.strength + step)
            else:
                return False
            return True
        if key == LINE_STYLE_KEY_CODE and "dash" in sections:
            self._cycle("dash")
            return True
        return False

    def reposition(self, anchor: QRect, bar: QRect, bounds: QRectF) -> None:
        """Open over `anchor` -- the style dot -- the way a family menu opens
        over its slot: above `bar`, below it when there is no room above
        inside `bounds`. All three are in the parent's coordinates.
        """
        size = QSize(self.width(), self.sizeHint().height())
        self.setGeometry(menu_geometry(size, anchor, bar, bounds))

    def paintEvent(self, event) -> None:
        paint_menu(self)
