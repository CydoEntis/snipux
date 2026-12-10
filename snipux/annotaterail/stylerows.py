"""One class for each row of the style popup. Each lays itself out, shows a
`ToolStyle`, and reports picks through the popup."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from snipux.design import tokens
from snipux.i18n import tr
from snipux.marks import TEXT_FONTS, ToolStyle
from snipux.rail import RailButton, Separator, style

from . import stylewidgets as widgets
from .rows import STRENGTHS, TEXT_SLIDER_RANGE, WIDTH_RANGE, nearest_strength


class Row(QWidget):
    def __init__(self, popup, spacing: int = style.Metric.GAP):
        super().__init__(popup)
        self.popup = popup
        self.box = QHBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(spacing)

    def set(self, **changes) -> None:
        self.popup.changed.emit(changes, "")

    def show_style(self, tool_style: ToolStyle) -> None:
        raise NotImplementedError


class ColourRow(Row):
    """The six inks, the recent custom ones, "+" and the eyedropper."""

    def __init__(self, popup, recent: tuple[str, ...]):
        super().__init__(popup)
        inks = list(style.INK_COLOURS) + [
            (colour, tr("Custom {value}", value=colour)) for colour in recent
        ]
        self.swatches: dict[str, widgets.Swatch] = {}
        for colour, name in inks:
            swatch = widgets.Swatch(colour, name, self)
            swatch.clicked.connect(lambda _=False, c=colour: self.set(colour=c))
            self.swatches[swatch.colour] = swatch
            self.box.addWidget(swatch)
        self.add_button = widgets.AddColour(tr("Custom colour"), self)
        self.add_button.clicked.connect(popup.customRequested)
        self.box.addWidget(self.add_button)
        self.dropper_button = RailButton(
            "eyedropper", tr("Pick from screenshot"), "I",
            size=style.Metric.BUTTON_SMALL, parent=self,
        )
        self.dropper_button.clicked.connect(popup.dropperRequested)
        self.box.addWidget(self.dropper_button)
        self.box.addStretch(1)

    def show_style(self, tool_style: ToolStyle) -> None:
        for colour, swatch in self.swatches.items():
            swatch.set_selected(colour == tool_style.colour.lower())


class SliderRow(Row):
    """A slider over the `ToolStyle` field `name`, with its value beside it."""

    def __init__(self, popup, name: str, bounds: tuple[int, int], lead: QWidget):
        super().__init__(popup, spacing=10)
        self.name = name
        self._drags = 0
        lead.setParent(self)
        self.box.addWidget(lead)
        self.slider = widgets.slider(bounds, self)
        self.slider.sliderPressed.connect(self._on_pressed)
        self.slider.valueChanged.connect(self._on_value)
        self.box.addWidget(self.slider, 1)
        self.value = QLabel(self)
        self.value.setFont(style.font(12, 400, mono=True))
        self.value.setStyleSheet(f"color: {style.colour('muted').name()};")
        self.value.setMinimumWidth(36)
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.box.addWidget(self.value)

    def _on_pressed(self) -> None:
        self._drags += 1

    def _on_value(self, value: int) -> None:
        # Named per drag, so two drags are two steps of undo.
        merging = f"{self.name}:{self._drags}" if self.slider.isSliderDown() else ""
        self.popup.changed.emit({self.name: value}, merging)

    def show_style(self, tool_style: ToolStyle) -> None:
        value = getattr(tool_style, self.name)
        blocked = self.slider.blockSignals(True)
        self.slider.setValue(value)
        self.slider.blockSignals(blocked)
        self.value.setText(f"{value}px")


class WidthRow(SliderRow):
    def __init__(self, popup):
        self.preview = widgets.StrokePreview()
        super().__init__(popup, "size", WIDTH_RANGE, self.preview)

    def show_style(self, tool_style: ToolStyle) -> None:
        super().show_style(tool_style)
        self.preview.set_stroke(tool_style.colour, tool_style.size)


class TextSizeRow(SliderRow):
    def __init__(self, popup):
        letter = QLabel("A")
        letter.setFont(style.font(13, 600))
        letter.setStyleSheet(f"color: {style.colour('muted').name()};")
        super().__init__(popup, "text_size", TEXT_SLIDER_RANGE, letter)


class ChoiceRow(Row):
    """Options of which the one matching the `ToolStyle` field is lit."""

    def __init__(self, popup, name: str, options: list[tuple[object, widgets.Option]]):
        super().__init__(popup)
        self.name = name
        self.options: dict = {}
        for value, option in options:
            option.setParent(self)
            option.clicked.connect(lambda _=False, v=value: self.set(**{self.name: v}))
            self.options[value] = option
            self.box.addWidget(option)
        self.box.addStretch(1)

    def chosen(self, tool_style: ToolStyle):
        return getattr(tool_style, self.name)

    def show_style(self, tool_style: ToolStyle) -> None:
        chosen = self.chosen(tool_style)
        for value, option in self.options.items():
            option.set_selected(value == chosen)


class StrengthRow(ChoiceRow):
    def __init__(self, popup):
        names = (tr("Light"), tr("Medium"), tr("Strong"))
        super().__init__(popup, "strength", [
            (value, widgets.Option(name, draw=widgets.strength_glyph(step)))
            for step, (value, name) in enumerate(zip(STRENGTHS, names))
        ])

    def chosen(self, tool_style: ToolStyle):
        return nearest_strength(tool_style.strength)


class FontRow(ChoiceRow):
    """The four typefaces, and the background box."""

    def __init__(self, popup):
        names = {
            "sans": tr("Sans"), "serif": tr("Serif"),
            "mono": tr("Mono"), "hand": tr("Handwritten"),
        }
        super().__init__(popup, "font", [
            (kind, widgets.Option(names[kind], draw=widgets.font_glyph(kind), width=38))
            for kind in TEXT_FONTS
        ])
        # Ahead of the stretch `ChoiceRow` ended with.
        self.box.insertWidget(len(self.options), Separator(self))
        self.box_option = widgets.Option(tr("Background box"), draw=widgets.box_glyph, parent=self)
        self.box_option.clicked.connect(lambda: self.set(box=not self.box_option.is_on))
        self.box.insertWidget(len(self.options) + 1, self.box_option)

    def show_style(self, tool_style: ToolStyle) -> None:
        super().show_style(tool_style)
        self.box_option.set_selected(tool_style.box)


def _fill_row(popup) -> ChoiceRow:
    return ChoiceRow(popup, "fill", [
        ("outline", widgets.Option(tr("Outline"), draw=widgets.fill_glyph(0.0))),
        ("both", widgets.Option(tr("Tint"), draw=widgets.fill_glyph(0.35))),
        ("filled", widgets.Option(tr("Solid"), draw=widgets.fill_glyph(1.0))),
    ])


def _dash_row(popup) -> ChoiceRow:
    return ChoiceRow(popup, "dash", [
        (value, widgets.Option(label, draw=widgets.dash_glyph(pattern)))
        for value, pattern, label in tokens.DASH_CYCLE
    ])


def _snap_row(popup) -> ChoiceRow:
    return ChoiceRow(popup, "snap", [
        (value, widgets.Option(label, label=label)) for value, label in tokens.SNAP_CYCLE
    ])


_BUILDERS = {
    "width": WidthRow, "textsize": TextSizeRow, "strength": StrengthRow,
    "font": FontRow, "fill": _fill_row, "dash": _dash_row, "snap": _snap_row,
}


def build(name: str, popup, recent: tuple[str, ...]) -> Row:
    if name == "colour":
        return ColourRow(popup, recent)
    return _BUILDERS[name](popup)
