"""The colour row, and the second one behind its +."""

from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QColorDialog, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ...i18n import tr
from . import panel, spec

_BLACK = "#17181b"


class Swatch(QPushButton):
    """A dot of one colour, ringed when it is the one in use."""

    def __init__(self, colour: str, name: str):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(22, 22)
        self.setToolTip(name)
        self.setAccessibleName(name)
        self.colour = colour
        self.is_selected = False

    def set_selected(self, selected: bool) -> None:
        self.is_selected = selected
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        centre = QPointF(self.width() / 2, self.height() / 2)
        dark = self.colour == _BLACK
        painter.setPen(QPen(QColor(255, 255, 255, 64), 1) if dark else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.colour))
        # The ring takes the room round a selected dot, over a gap.
        radius = 7.5 if self.is_selected else 9.0
        painter.drawEllipse(centre, radius, radius)
        if self.is_selected:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(panel.MUTED if dark else self.colour), 1.5))
            painter.drawEllipse(centre, 10.2, 10.2)
        painter.end()


class ColourRows(QWidget):
    colourPicked = Signal(str)
    eyedropRequested = Signal()
    # The second row opened or shut, so the pop-up is another height.
    resized = Signal()

    def __init__(self):
        super().__init__()
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self.swatches: dict[str, Swatch] = {}
        column.addWidget(self._build_main())
        self.extra = QWidget()
        self._extra_row = QHBoxLayout(self.extra)
        self._extra_row.setContentsMargins(0, 0, 0, 0)
        self._extra_row.setSpacing(6)
        column.addWidget(self.extra)
        self.extra.hide()
        self._recent: tuple[str, ...] | None = None
        self._colour = ""

    def _build_main(self) -> QWidget:
        main = QWidget()
        row = QHBoxLayout(main)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        for colour, name in spec.MAIN_COLOURS:
            row.addWidget(self._swatch(colour, name))
        self.more_button = panel.IconButton("plus", tr("More colours"), side=22, glyph=12)
        self.more_button.clicked.connect(self._toggle_extra)
        row.addWidget(self.more_button)
        eyedropper = panel.IconButton(
            "eyedropper", tr("Pick a colour from the picture"), side=24, glyph=14
        )
        eyedropper.clicked.connect(self.eyedropRequested)
        row.addWidget(eyedropper)
        row.addStretch(1)
        return main

    def _swatch(self, colour: str, name: str) -> Swatch:
        swatch = Swatch(colour, name)
        swatch.clicked.connect(lambda _=False, c=colour: self.colourPicked.emit(c))
        self.swatches[colour] = swatch
        return swatch

    def _fill_extra(self, recent: tuple[str, ...]) -> None:
        main = {colour for colour, _name in spec.MAIN_COLOURS}
        while self._extra_row.count():
            widget = self._extra_row.takeAt(0).widget()
            if widget is not None:
                self.swatches.pop(getattr(widget, "colour", None), None)
                widget.hide()
                widget.deleteLater()
        named = dict(spec.MORE_COLOURS)
        for colour in recent:
            named.setdefault(colour, tr("Picked {colour}", colour=colour))
        for colour, name in named.items():
            if colour not in main:
                self._extra_row.addWidget(self._swatch(colour, name))
        custom = panel.IconButton("sliders", tr("Custom colour"), side=22, glyph=12)
        custom.clicked.connect(self._choose_custom)
        self._extra_row.addWidget(custom)
        self._extra_row.addStretch(1)

    def show_colour(self, colour: str, recent: tuple[str, ...]) -> None:
        if recent != self._recent:
            self._recent = recent
            self._fill_extra(recent)
        self._colour = colour
        for each, swatch in self.swatches.items():
            swatch.set_selected(each.lower() == colour.lower())

    def _toggle_extra(self) -> None:
        self.extra.setVisible(self.extra.isHidden())
        self.more_button.set_on(not self.extra.isHidden())
        self.resized.emit()

    def _choose_custom(self) -> None:
        # An invalid colour is what Cancel returns.
        chosen = QColorDialog.getColor(QColor(self._colour), self, tr("Custom colour"))
        if chosen.isValid():
            self.colourPicked.emit(chosen.name())
