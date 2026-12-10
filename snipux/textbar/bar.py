"""The bar itself. Nothing in it takes focus: the label being typed keeps it."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget

from snipux.i18n import tr
from snipux.marks import TEXT_FONTS, TEXT_SIZE_RANGE, ToolStyle
from snipux.rail import Menu, MenuHost, RailButton, Surface, style
from snipux.shapes.fonts import text_font

from .buttons import BoldButton, BoxButton, ColourDot, SizeValue

_SIZE_STEP = 2
_FONT_W = 104


def font_names() -> dict[str, str]:
    names = (tr("Sans"), tr("Serif"), tr("Mono"), tr("Handwritten"))
    return dict(zip(TEXT_FONTS, names))


class TextBar(Surface):
    # `ToolStyle` fields to change, by name.
    styleChanged = Signal(dict)

    def __init__(self, popups: MenuHost, parent: QWidget | None = None):
        super().__init__(parent, radius=9, padding=4)
        self._popups = popups
        self._style: ToolStyle | None = None
        self.font_menu = Menu(parent, min_width=170)
        self.font_menu.hide()
        self._add_type_controls()
        self.add_separator()
        self.dots = [self.add(ColourDot(colour, name)) for colour, name in style.INK_COLOURS]
        for dot in self.dots:
            dot.clicked.connect(lambda _=False, c=dot.colour: self.styleChanged.emit({"colour": c}))
        self.hide()

    def _add_type_controls(self) -> None:
        small = style.Metric.BUTTON_SMALL
        self.font_button = self.add(
            RailButton(tip=tr("Font"), label=" ", chevron="down", size=small, width=_FONT_W)
        )
        self.font_button.clicked.connect(self._toggle_fonts)
        self.add_separator()
        self.smaller = self.add(RailButton("minus", tr("Smaller"), size=small))
        self.size_value = self.add(SizeValue(self))
        self.bigger = self.add(RailButton("plus", tr("Bigger"), size=small))
        self.smaller.clicked.connect(lambda: self._step(-_SIZE_STEP))
        self.bigger.clicked.connect(lambda: self._step(_SIZE_STEP))
        self.add_separator()
        self.bold = self.add(BoldButton(tr("Bold"), "Ctrl B"))
        self.box = self.add(BoxButton(tr("Background box")))
        self.bold.clicked.connect(lambda: self.styleChanged.emit({"bold": not self._style.bold}))
        self.box.clicked.connect(lambda: self.styleChanged.emit({"box": not self._style.box}))

    def show_style(self, shown: ToolStyle) -> None:
        if shown == self._style:
            return
        self._style = shown
        self.font_button.set_label(font_names()[shown.font])
        self.size_value.set_value(shown.text_size)
        self.bold.set_on(shown.bold)
        self.box.set_on(shown.box)
        for dot in self.dots:
            dot.set_on(dot.colour.lower() == shown.colour.lower())
        self.adjustSize()

    def close_menu(self) -> None:
        if self._popups.current is self.font_menu:
            self._popups.close(animate=False)

    def _step(self, by: int) -> None:
        low, high = TEXT_SIZE_RANGE
        size = max(low, min(self._style.text_size + by, high))
        self.styleChanged.emit({"text_size": size})

    def _toggle_fonts(self) -> None:
        """Every typeface, each written in itself."""
        if self._popups.current is not self.font_menu:
            self.font_menu.clear()
            for kind, name in font_names().items():
                row = self.font_menu.add_row(
                    name,
                    checked=kind == self._style.font,
                    label_font=text_font(kind, 17 if kind == "hand" else 14, bold=False),
                )
                row.clicked.connect(lambda _=False, k=kind: self._pick_font(k))
        side = "up" if self.tip_side == "above" else "down"
        self._popups.toggle(self.font_menu, self.font_button, side=side)

    def _pick_font(self, kind: str) -> None:
        self._popups.close()
        self.styleChanged.emit({"font": kind})
