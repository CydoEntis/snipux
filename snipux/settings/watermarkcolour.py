"""The colour row of the watermark's text."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QButtonGroup, QColorDialog, QHBoxLayout, QWidget

from ..design import tokens
from ..i18n import tr
from ..winchrome import SecondaryButton
from .watermarkcontrols import ColorSwatch, style_label


class WatermarkColour(QWidget):
    """The preset swatches, one for any other colour, and Custom…."""

    changed = Signal()

    def __init__(self, colour: str, parent: QWidget | None = None):
        super().__init__(parent)
        mark = tokens.WatermarkMetric
        self._value = colour
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(mark.SWATCH_GAP)
        row.addWidget(style_label(tr("Colour")))
        self.swatches = [self._preset(tokens.colour_name(name), value) for name, value in tokens.WATERMARK_SWATCHES]
        # A colour from the picker gets a swatch of its own, shown only
        # while it is one the presets do not already hold.
        self.custom = ColorSwatch(tr("Custom"), colour)
        self.custom.clicked.connect(lambda _c=False: self._pick(self.custom.color))
        for swatch in [*self.swatches, self.custom]:
            self._group.addButton(swatch)
            row.addWidget(swatch)
        custom = SecondaryButton(tr("Custom…"))
        custom.clicked.connect(lambda _checked=False: self.choose())
        row.addSpacing(mark.SWATCH_GAP)
        row.addWidget(custom)
        row.addStretch()
        self._refresh()

    def _preset(self, name: str, value: str) -> ColorSwatch:
        swatch = ColorSwatch(name, value)
        swatch.clicked.connect(lambda _c=False: self._pick(value))
        return swatch

    def value(self) -> str:
        return self._value

    def choose(self, colour: QColor | str | None = None) -> None:
        """Pick any colour. `colour` is only ever passed by tests: the
        colour dialog, like the file dialog, cannot be driven offscreen."""
        if colour is None:
            colour = QColorDialog.getColor(
                QColor(self._value), self.window(), tr("Watermark colour")
            )
        colour = QColor(colour)
        if colour.isValid():
            self._pick(colour.name())

    def _pick(self, colour: str) -> None:
        self._value = QColor(colour).name()
        self._refresh()
        self.changed.emit()

    def _refresh(self) -> None:
        presets = {value.lower() for _name, value in tokens.WATERMARK_SWATCHES}
        is_custom = self._value.lower() not in presets
        if is_custom:
            self.custom.set_color(self._value)
        self.custom.setVisible(is_custom)
        for swatch in self.swatches:
            swatch.setChecked(swatch.color.lower() == self._value.lower())
        self.custom.setChecked(is_custom)
