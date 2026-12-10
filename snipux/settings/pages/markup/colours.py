"""Picking a colour on the Markup page: a row of swatches, or a dropdown."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QSizePolicy, QWidget

from ....design import tokens
from ....i18n import tr
from ... import kit

# "Each tool's own" is not one colour, so it is drawn as a pie of the colours
# the tools ship with.
EACH_TOOLS_OWN = ("#e3ff4f", "#ef4444", "#38bdf8", "#facc15")
# The dropdown entry that opens the colour dialog instead of being a colour.
_CUSTOM = "custom"


def colour_name(value: str, swatches=tokens.SETTINGS_SWATCHES) -> str:
    """The swatch's own name for `value`, or the hex where it has none."""
    for name, colour in swatches:
        if colour.lower() == value.lower():
            return tokens.colour_name(name)
    return value.upper()


def ask_colour(parent: QWidget, current: str | None, title: str) -> str | None:
    """Any colour, as `#rrggbb`, or None if the dialog was cancelled."""
    chosen = QColorDialog.getColor(QColor(current or "#ffffff"), parent.window(), title)
    return chosen.name() if chosen.isValid() else None


class ColourSwatches(QWidget):
    """`swatches` are (name, #rrggbb); `inherit` names a first choice whose
    value is None. A colour that is none of them gets a swatch of its own,
    so a stored one is always shown."""

    changed = Signal(object)

    def __init__(self, swatches, value: str | None, name: str, *, inherit: str = ""):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.setAccessibleName(name)
        self._title = name
        self._options = [(colour, tokens.colour_name(n), colour) for n, colour in swatches]
        if inherit:
            self._options.insert(0, (None, inherit, EACH_TOOLS_OWN))
        self.swatches = kit.Swatches(self._with_custom(value), value, name, small=True)
        self.custom = kit.Button(tr("Custom…"), small=True)
        self.custom.clicked.connect(lambda _on=False: self.choose())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        row.addWidget(self.swatches)
        row.addWidget(self.custom)
        self.swatches.changed.connect(self.changed)

    def value(self) -> str | None:
        return self.swatches.value()

    def choose(self, colour: str | None = None) -> None:
        """Pick any colour. `colour` is only passed by tests: the colour
        dialog cannot be driven offscreen."""
        colour = colour or ask_colour(self, self.value(), self._title)
        if colour is None:
            return
        colour = QColor(colour).name()
        if colour == self.value():
            return
        self.swatches.set_value(colour)
        self.swatches.set_options(self._with_custom(colour))
        self.changed.emit(colour)

    def _with_custom(self, value: str | None) -> list:
        if value is None or any(value == option for option, _n, _c in self._options):
            return self._options
        return [*self._options, (value, value.upper(), value)]


class ColourDropdown(kit.Dropdown):
    """A colour, or None for whatever `set_inherit` last said that means.
    `picked` carries the user's new choice."""

    picked = Signal(object)

    def __init__(self, value: str | None, name: str):
        super().__init__([], None, name)
        self.setIconSize(QSize(12, 12))
        self._title = name
        self._colour = value
        self._inherit = ("", EACH_TOOLS_OWN)
        self._fill()
        self.activated.connect(lambda _index: self._activated())

    def colour(self) -> str | None:
        return self._colour

    def set_colour(self, value: str | None) -> None:
        self._colour = value
        self._fill()

    def set_inherit(self, text: str, colours) -> None:
        self._inherit = (text, tuple(colours))
        self._fill()

    def choose(self, colour: str | None = None) -> None:
        """Pick any colour; `colour` is only passed by tests."""
        colour = colour or ask_colour(self, self._colour, self._title)
        if colour is None:
            self._fill()
            return
        self._take(QColor(colour).name())

    def _activated(self) -> None:
        data = self.currentData()
        if data == _CUSTOM:
            self.choose()
        else:
            self._take(data)

    def _take(self, colour: str | None) -> None:
        changed = colour != self._colour
        self.set_colour(colour)
        if changed:
            self.picked.emit(colour)

    def _fill(self) -> None:
        self.clear()
        text, colours = self._inherit
        self.addItem(_dot(colours), text, None)
        values = [colour for _name, colour in tokens.SETTINGS_SWATCHES]
        if self._colour is not None and self._colour not in values:
            values.append(self._colour)
        for colour in values:
            self.addItem(_dot((colour,)), colour_name(colour), colour)
        self.addItem(tr("Custom…"), _CUSTOM)
        # Not `findData(None)`, which matches nothing.
        self.setCurrentIndex(0 if self._colour is None else self.findData(self._colour))


def _dot(colours) -> QIcon:
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    sweep = 360 * 16 // len(colours)
    for index, colour in enumerate(colours):
        painter.setBrush(QColor(colour))
        painter.drawPie(QRectF(1, 1, 22, 22), index * sweep, sweep)
    # A hairline, so the near-black colour has an edge on the dark field.
    painter.setPen(QColor(255, 255, 255, 60))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QRectF(1, 1, 22, 22))
    painter.end()
    return QIcon(pixmap)
